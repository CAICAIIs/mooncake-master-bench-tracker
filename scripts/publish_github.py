#!/usr/bin/env python3
"""Publish explicit benchmark artifact manifests atomically via GitHub Git Data
REST API, enable GitHub Pages only on 404, and maintain paginated, marker-verified
idempotent rolling monthly GitHub Issues & deduplicated Regression Alerts.
"""

from __future__ import annotations

import base64
import contextlib
import hashlib
import json
import os
import re
import shlex
import signal
import stat
import subprocess
import sys
import threading
import time
from collections.abc import Iterator
from pathlib import Path, PurePosixPath
from typing import Any

import requests

ALLOWED_ARTIFACT_ROOTS = ("history", "reports", "docs")
MAX_ARTIFACT_BYTES = 10 * 1024 * 1024  # 10 MiB safety cap per artifact


def load_github_token(token_file: Path | None) -> str:
    env_tok = os.environ.get("GITHUB_TOKEN") or os.environ.get("GH_TOKEN")
    if env_tok:
        return env_tok.strip()
    if token_file and token_file.is_file():
        return token_file.read_text(encoding="utf-8").strip()
    raise RuntimeError(
        f"GitHub token not found in GITHUB_TOKEN/GH_TOKEN or {token_file}"
    )


@contextlib.contextmanager
def _defer_termination_signals() -> Iterator[list[int]]:
    """Defer SIGINT/SIGTERM across critical post-PATCH local install/sync so an
    interrupt can never exit silently without printing the recovery command.
    """
    received: list[int] = []
    if threading.current_thread() is not threading.main_thread():
        yield received
        return
    sigs = {signal.SIGINT, signal.SIGTERM}
    has_mask = hasattr(signal, "pthread_sigmask")
    if has_mask:
        signal.pthread_sigmask(signal.SIG_BLOCK, sigs)
    prev_int = signal.getsignal(signal.SIGINT)
    prev_term = signal.getsignal(signal.SIGTERM)

    def _record(signum: int, _frame: Any) -> None:
        received.append(signum)

    try:
        signal.signal(signal.SIGINT, _record)
        signal.signal(signal.SIGTERM, _record)
    finally:
        if has_mask:
            signal.pthread_sigmask(signal.SIG_UNBLOCK, sigs)

    try:
        yield received
    finally:
        if has_mask:
            signal.pthread_sigmask(signal.SIG_BLOCK, sigs)
        try:
            signal.signal(signal.SIGINT, prev_int)
            signal.signal(signal.SIGTERM, prev_term)
        finally:
            if has_mask:
                signal.pthread_sigmask(signal.SIG_UNBLOCK, sigs)


def _git(cmd: list[str], cwd: Path, check: bool = True) -> subprocess.CompletedProcess[str]:
    proc = subprocess.run(
        ["git", *cmd],
        cwd=str(cwd),
        stdout=subprocess.PIPE,
        stderr=subprocess.PIPE,
        text=True,
        timeout=60,
        check=False,
    )
    if check and proc.returncode != 0:
        raise RuntimeError(
            f"git {' '.join(cmd)} failed ({proc.returncode}):\n{proc.stderr}"
        )
    return proc


def _api_request(
    method: str,
    url: str,
    headers: dict[str, str],
    json_body: dict[str, Any] | None = None,
    params: dict[str, Any] | None = None,
    timeout: int = 30,
    retries: int = 3,
) -> requests.Response:
    last_exc: Exception | None = None
    for attempt in range(1, retries + 1):
        try:
            resp = requests.request(
                method,
                url,
                headers=headers,
                json=json_body,
                params=params,
                timeout=timeout,
            )
            if resp.status_code >= 500 and attempt < retries:
                time.sleep(2 * attempt)
                continue
            return resp
        except requests.RequestException as exc:
            last_exc = exc
            if attempt < retries:
                time.sleep(2 * attempt)
                continue
    raise RuntimeError(f"GitHub API {method} {url} failed after {retries} attempts: {last_exc}")


_NEXT_LINK_RE = re.compile(r'<([^>]+)>;\s*rel="next"')


def _iter_paginated(
    url: str,
    headers: dict[str, str],
    params: dict[str, Any] | None = None,
    max_pages: int = 50,
) -> list[dict[str, Any]]:
    """Follow GitHub Link rel='next' pagination until exhausted. Raises
    RuntimeError if pagination exceeds max_pages rather than silently returning
    truncated results that could trigger duplicate Issue/Comment creation.
    """
    items: list[dict[str, Any]] = []
    cur_url: str | None = url
    cur_params = dict(params or {})
    cur_params.setdefault("per_page", 100)
    for _ in range(max_pages):
        if not cur_url:
            return items
        resp = _api_request("GET", cur_url, headers, params=cur_params)
        resp.raise_for_status()
        page_data = resp.json()
        if isinstance(page_data, list):
            items.extend(page_data)
        link = resp.headers.get("Link", "")
        m = _NEXT_LINK_RE.search(link)
        cur_url = m.group(1) if m else None
        cur_params = {}
    if cur_url is not None:
        raise RuntimeError(
            f"GitHub pagination for {url} exceeded max_pages={max_pages} with more pages remaining"
        )
    return items


def _validate_artifact_path(repo_root: Path, rel: str) -> Path:
    """Reject symlinks, path traversal, disallowed roots, and oversized files."""
    rel_clean = rel.strip().lstrip("/")
    p = Path(rel_clean)
    if p.is_absolute() or ".." in p.parts:
        raise ValueError(f"Disallowed artifact path traversal: {rel}")
    if not p.parts or p.parts[0] not in ALLOWED_ARTIFACT_ROOTS:
        raise ValueError(f"Artifact path outside allowed roots {ALLOWED_ARTIFACT_ROOTS}: {rel}")
    full = repo_root / p
    # Check every path component for symlinks to prevent symlink escape.
    cur = repo_root
    for part in p.parts:
        cur = cur / part
        if cur.is_symlink():
            raise ValueError(f"Symlink disallowed in published artifact path: {cur}")
    resolved = full.resolve()
    if repo_root.resolve() not in resolved.parents:
        raise ValueError(f"Resolved artifact path escapes repository root: {rel}")
    if not resolved.is_file():
        raise FileNotFoundError(f"Artifact file missing: {resolved}")
    if resolved.stat().st_size > MAX_ARTIFACT_BYTES:
        raise ValueError(f"Artifact exceeds {MAX_ARTIFACT_BYTES} bytes: {rel}")
    return resolved


def _assert_no_symlink_target(repo_root: Path, rel: str) -> Path:
    """Validate that writing to repo_root/rel cannot traverse outside repo_root
    or overwrite a symlink target.
    """
    rel_clean = rel.strip().lstrip("/")
    p = Path(rel_clean)
    if p.is_absolute() or ".." in p.parts:
        raise ValueError(f"Disallowed target path traversal: {rel}")
    if not p.parts or p.parts[0] not in ALLOWED_ARTIFACT_ROOTS:
        raise ValueError(f"Target path outside allowed roots {ALLOWED_ARTIFACT_ROOTS}: {rel}")
    cur = repo_root
    for part in p.parts:
        cur = cur / part
        if cur.is_symlink():
            raise ValueError(f"Symlink disallowed at destination path: {cur}")
    resolved_parent = cur.parent.resolve()
    root_resolved = repo_root.resolve()
    if resolved_parent != root_resolved and root_resolved not in resolved_parent.parents:
        raise ValueError(f"Destination escapes repository root: {rel}")
    return cur


def _parse_history_keys(raw_text: str) -> tuple[set[str], int]:
    keys: set[str] = set()
    count = 0
    for line in raw_text.splitlines():
        line = line.strip()
        if not line:
            continue
        row = json.loads(line)
        count += 1
        key = row.get("run_id") or row.get("date")
        if isinstance(key, str) and key:
            keys.add(key)
    return keys, count


def _verify_history_preserves_committed(
    repo_root: Path, parent_sha: str, staged_history_path: Path
) -> None:
    """Verify staged history/history.jsonl never drops previously committed dates
    from `parent_sha:history/history.jsonl` (protects against deleted/truncated worktree files).
    Fails closed on any git error; only permits initialization when ls-tree proves absence.
    """
    ls_proc = _git(
        ["ls-tree", "--name-only", parent_sha, "--", "history/history.jsonl"],
        cwd=repo_root,
        check=True,
    )
    if not ls_proc.stdout.strip():
        return  # Verified absent in parent_sha (initial history creation)
    show_proc = _git(
        ["show", f"{parent_sha}:history/history.jsonl"],
        cwd=repo_root,
        check=True,
    )
    committed_dates, committed_count = _parse_history_keys(show_proc.stdout)
    if not committed_dates and committed_count == 0:
        return
    staged_dates, staged_count = _parse_history_keys(
        staged_history_path.read_text(encoding="utf-8")
    )
    missing = sorted(committed_dates - staged_dates)
    if missing or staged_count < committed_count:
        raise RuntimeError(
            f"Refusing to publish truncated history/history.jsonl: "
            f"staged={staged_count} < committed={committed_count}, missing_dates={missing[:5]}"
        )


def push_tracker_artifacts(
    repo_root: Path,
    cfg: dict[str, Any],
    commit_msg: str,
    token: str,
    artifact_paths: list[str] | None = None,
    source_root: Path | None = None,
    dry_run: bool = False,
    delete_paths: list[str] | None = None,
) -> str:
    """Publish validated artifact files from `source_root` (default `repo_root`)
    atomically to the tracker repository via GitHub Git Data REST API.
    If `source_root != repo_root`, atomically installs the validated files into
    `repo_root` ONLY after the remote ref update succeeds, then non-destructively
    advances HEAD/index via `git reset --mixed <new_commit_sha>` without touching
    unrelated working-tree files.
    """
    tcfg = cfg["tracker"]
    signoff = (tcfg.get("signoff") or "").strip()
    full_msg = f"{commit_msg}\n\n{signoff}" if signoff else commit_msg
    src_root = source_root if source_root is not None else repo_root

    if artifact_paths is None:
        porcelain = _git(
            ["status", "--porcelain", "--untracked-files=all", "--", *ALLOWED_ARTIFACT_ROOTS],
            cwd=repo_root,
        ).stdout
        artifact_paths = []
        for line in porcelain.splitlines():
            if len(line) >= 4 and "D" not in line[:2]:
                artifact_paths.append(line[3:].strip().strip('"'))

    validated: list[tuple[str, Path]] = []
    for rel in sorted(set(artifact_paths)):
        validated.append((rel, _validate_artifact_path(src_root, rel)))
        # Pre-validate destination in repo_root before publishing anything.
        _assert_no_symlink_target(repo_root, rel)

    if dry_run:
        local_sha = _git(["rev-parse", "HEAD"], cwd=repo_root).stdout.strip()
        print(
            f"[publish] dry-run: {len(validated)} validated artifact(s); skipping remote publish (HEAD={local_sha[:9]})",
            flush=True,
        )
        return local_sha

    tracker_repo = tcfg["repo"]
    branch = tcfg["branch"]
    api_base = f"https://api.github.com/repos/{tracker_repo}"
    headers = {
        "Authorization": f"Bearer {token}",
        "Accept": "application/vnd.github+json",
        "X-GitHub-Api-Version": "2022-11-28",
    }

    ref_resp = _api_request("GET", f"{api_base}/git/ref/heads/{branch}", headers)
    ref_resp.raise_for_status()
    parent_sha = ref_resp.json()["object"]["sha"]

    # Guard against silently overwriting newer remote history if local clone is behind.
    local_head = _git(["rev-parse", "HEAD"], cwd=repo_root).stdout.strip()
    if local_head != parent_sha:
        raise RuntimeError(
            f"Refusing to publish: local tracker HEAD ({local_head[:9]}) does not match "
            f"remote {tracker_repo}@{branch} ({parent_sha[:9]}). Pull/reconcile remote history first."
        )

    # Preflight BEFORE any remote write: validate fetch_mirrors config so malformed
    # mirror entries fail before mutating the remote ref.
    raw_mirrors = tcfg.get("fetch_mirrors") or []
    if not isinstance(raw_mirrors, list) or any(
        not isinstance(m, str) or not m.strip() for m in raw_mirrors
    ):
        raise ValueError("tracker.fetch_mirrors must be a list of non-empty URL strings")
    fetch_urls = [
        f"{m.strip().rstrip('/')}/https://github.com/{tracker_repo}.git" for m in raw_mirrors
    ] + [f"https://github.com/{tracker_repo}.git"]

    # Preflight BEFORE any remote write: ensure non-artifact files, manifest targets
    # (when staging from an external directory), and git index are clean so local HEAD
    # and files can always sync cleanly after remote ref update.
    # Fail closed (check=True) on any git error.
    non_artifact_dirty = _git(
        [
            "status",
            "--porcelain",
            "--untracked-files=all",
            "--",
            ":!history",
            ":!reports",
            ":!docs",
        ],
        cwd=repo_root,
        check=True,
    ).stdout.strip()
    if non_artifact_dirty:
        raise RuntimeError(
            "Refusing to publish: local tracker repo has modified/untracked non-artifact files; "
            "clean or commit them first so local HEAD stays synchronized with remote."
        )
    tracked_in_head: set[str] = set()
    tracked_head_sha256: dict[str, str] = {}
    if src_root.resolve() != repo_root.resolve() and validated:
        manifest_rels = [rel for rel, _ in validated]
        # Determine tracked targets strictly from git's committed tree at parent_sha
        # (immune to concurrent filesystem creation after git status).
        ls_tracked = _git(
            ["ls-tree", "-r", "--name-only", parent_sha, "--", *manifest_rels],
            cwd=repo_root,
            check=True,
        )
        tracked_in_head = {line.strip() for line in ls_tracked.stdout.splitlines() if line.strip()}
        # Explicit --untracked-files=all --ignored overrides user git config
        # status.showUntrackedFiles=no and catches existing untracked/ignored targets too.
        manifest_dirty = _git(
            [
                "status",
                "--porcelain",
                "--untracked-files=all",
                "--ignored",
                "--",
                *manifest_rels,
            ],
            cwd=repo_root,
            check=True,
        ).stdout.strip()
        if manifest_dirty:
            raise RuntimeError(
                "Refusing to publish: local tracker repo has uncommitted/untracked/ignored "
                "file(s) at target artifact path(s); clean or reconcile them before publishing."
            )
        for rel in tracked_in_head:
            show_b = subprocess.run(
                ["git", "show", f"{parent_sha}:{rel}"],
                cwd=str(repo_root),
                stdout=subprocess.PIPE,
                stderr=subprocess.PIPE,
                check=False,
            )
            if show_b.returncode != 0:
                raise RuntimeError(
                    f"git show {parent_sha}:{rel} failed ({show_b.returncode}): "
                    f"{show_b.stderr.decode('utf-8', errors='replace').strip()}"
                )
            tracked_head_sha256[rel] = hashlib.sha256(show_b.stdout).hexdigest()
    staged_index = _git(["diff", "--cached", "--name-only"], cwd=repo_root, check=True).stdout.strip()
    if staged_index:
        raise RuntimeError(
            "Refusing to publish: local tracker repo has staged changes in git index."
        )

    # Preflight BEFORE any remote write: ensure staged history/history.jsonl never drops
    # committed history from parent_sha (even if the local worktree copy was truncated/deleted).
    for rel, fpath in validated:
        if rel == "history/history.jsonl":
            _verify_history_preserves_committed(repo_root, parent_sha, fpath)

    parent_commit_resp = _api_request("GET", f"{api_base}/git/commits/{parent_sha}", headers)
    parent_commit_resp.raise_for_status()
    base_tree_sha = parent_commit_resp.json()["tree"]["sha"]

    if not validated and not delete_paths:
        print(f"[publish] no artifact changes to publish (HEAD={parent_sha[:9]})", flush=True)
        return parent_sha

    tree_entries: list[dict[str, Any]] = []
    seen_upload_paths: set[str] = set()
    normalized_deletes: list[str] = []
    for rel, fpath in validated:
        seen_upload_paths.add(rel)
        raw_bytes = fpath.read_bytes()
        blob_resp = _api_request(
            "POST",
            f"{api_base}/git/blobs",
            headers,
            json_body={
                "content": base64.b64encode(raw_bytes).decode("ascii"),
                "encoding": "base64",
            },
            timeout=60,
        )
        blob_resp.raise_for_status()
        tree_entries.append(
            {
                "path": rel,
                "mode": "100644",
                "type": "blob",
                "sha": blob_resp.json()["sha"],
            }
        )
    for del_rel in (delete_paths or []):
        del_norm = str(PurePosixPath(del_rel))
        if del_norm in seen_upload_paths or not del_norm.startswith("reports/latest/charts/"):
            continue
        _validate_artifact_path(repo_root, del_norm)
        normalized_deletes.append(del_norm)
        tree_entries.append(
            {
                "path": del_norm,
                "mode": "100644",
                "type": "blob",
                "sha": None,
            }
        )

    tree_resp = _api_request(
        "POST",
        f"{api_base}/git/trees",
        headers,
        json_body={"base_tree": base_tree_sha, "tree": tree_entries},
    )
    tree_resp.raise_for_status()
    new_tree_sha = tree_resp.json()["sha"]

    author_name = tcfg.get("git_author_name") or "benchmark-bot"
    author_email = tcfg.get("git_author_email") or f"{author_name}@users.noreply.github.com"
    commit_resp = _api_request(
        "POST",
        f"{api_base}/git/commits",
        headers,
        json_body={
            "message": full_msg,
            "tree": new_tree_sha,
            "parents": [parent_sha],
            "author": {
                "name": author_name,
                "email": author_email,
            },
        },
    )
    commit_resp.raise_for_status()
    new_commit_sha = commit_resp.json()["sha"]

    all_manifest_str = ", ".join(repr(rel) for rel, _ in validated)
    recovery_sync_cmd = (
        f"git -C {shlex.quote(str(repo_root))} fetch origin {shlex.quote(branch)} && "
        f"git -C {shlex.quote(str(repo_root))} reset --mixed {new_commit_sha}"
    )

    # Defer SIGINT/SIGTERM continuously from PATCH through local install, HEAD sync,
    # AND stderr recovery-command emission so an interrupt at any instruction (including
    # right at SIG_UNBLOCK) can never exit without printing the full 40-char SHA + recovery steps.
    patch_err: BaseException | None = None
    patch_uncertain = False
    install_err: BaseException | None = None
    conflict_rel: str | None = None
    installed_rels: set[str] = set()
    synced = False
    last_sync_err = "no fetch URL succeeded"
    final_err_msg: str | None = None

    with _defer_termination_signals() as deferred:
        patch_confirmed = False
        try:
            # retries=1 ensures a single PATCH attempt; on any timeout/error we immediately
            # verify remote ref via GET before deciding outcome (never blind PATCH->PATCH->PATCH).
            upd_resp = _api_request(
                "PATCH",
                f"{api_base}/git/refs/heads/{branch}",
                headers,
                json_body={"sha": new_commit_sha, "force": False},
                retries=1,
            )
            upd_resp.raise_for_status()
            patch_confirmed = True
        except BaseException as exc:
            # Verify whether remote ref actually advanced to new_commit_sha despite exception/timeout.
            try:
                chk_resp = _api_request("GET", f"{api_base}/git/ref/heads/{branch}", headers, retries=1)
                chk_resp.raise_for_status()
                remote_sha = chk_resp.json().get("object", {}).get("sha")
                if remote_sha == new_commit_sha:
                    patch_confirmed = True
                else:
                    patch_err = exc
            except BaseException:
                patch_err = exc
                patch_uncertain = True

        if patch_confirmed:
            try:
                try:
                    print(
                        f"[publish] published {len(tree_entries)} artifact(s) via GitHub API -> {tracker_repo}@{new_commit_sha}",
                        flush=True,
                    )
                except OSError:
                    # Never fail local sync after remote PATCH solely because stdout pipe closed.
                    pass

                if src_root.resolve() != repo_root.resolve():
                    import tempfile

                    for rel, src_path in validated:
                        dst_path = _assert_no_symlink_target(repo_root, rel)
                        dst_path.parent.mkdir(parents=True, exist_ok=True)
                        fd, tmp_name = tempfile.mkstemp(
                            prefix=f".{dst_path.name}.", suffix=".tmp", dir=str(dst_path.parent)
                        )
                        tmp_p = Path(tmp_name)
                        try:
                            with os.fdopen(fd, "wb") as f:
                                f.write(src_path.read_bytes())
                                f.flush()
                                os.fsync(f.fileno())
                            os.chmod(tmp_p, 0o644)
                            if rel in tracked_in_head:
                                # Atomic move-aside -> O_NOFOLLOW+fstat regular-file verify -> SHA-256 ->
                                # os.link no-overwrite -> post-link old-inode re-verify before removing backup.
                                expected_hash = tracked_head_sha256[rel]
                                bak_p = dst_path.parent / f".{dst_path.name}.bak-{os.getpid()}-{time.monotonic_ns()}"
                                try:
                                    os.rename(dst_path, bak_p)
                                except FileNotFoundError:
                                    conflict_rel = rel
                                    raise FileExistsError(
                                        f"tracked target {rel!r} disappeared locally since preflight"
                                    )
                                bak_fd: int | None = None
                                linked_new = False
                                link_eexist = False
                                try:
                                    open_flags = (
                                        os.O_RDONLY
                                        | getattr(os, "O_NOFOLLOW", 0)
                                        | getattr(os, "O_NONBLOCK", 0)
                                    )
                                    try:
                                        bak_fd = os.open(bak_p, open_flags)
                                        st_init = os.fstat(bak_fd)
                                        if not stat.S_ISREG(st_init.st_mode):
                                            raise ValueError(f"tracked target {rel!r} is not a regular file")
                                    except (OSError, ValueError):
                                        conflict_rel = rel
                                        raise

                                    def _stat_sig(fd_num: int) -> tuple[int, int, int]:
                                        st = os.fstat(fd_num)
                                        return (st.st_size, st.st_mtime_ns, st.st_ctime_ns)

                                    def _hash_fd(fd_num: int) -> str:
                                        os.lseek(fd_num, 0, os.SEEK_SET)
                                        h = hashlib.sha256()
                                        while True:
                                            chunk = os.read(fd_num, 65536)
                                            if not chunk:
                                                break
                                            h.update(chunk)
                                        return h.hexdigest()

                                    sig_before = _stat_sig(bak_fd)
                                    if _hash_fd(bak_fd) != expected_hash or _stat_sig(bak_fd) != sig_before:
                                        conflict_rel = rel
                                        raise FileExistsError(
                                            f"tracked target {rel!r} changed locally since preflight"
                                        )
                                    try:
                                        os.link(tmp_p, dst_path)
                                        linked_new = True
                                    except FileExistsError:
                                        # Preserve BOTH any concurrent dst_path and backup bak_p on disk
                                        # (never restore/delete bak_p even if dst_path disappears transiently).
                                        link_eexist = True
                                        conflict_rel = rel
                                        raise

                                    # Re-check stat metadata + SHA-256 + post-hash stat metadata BEFORE deleting
                                    # backup to catch concurrent old-fd writes (including in-place rewrites of
                                    # already-read blocks during hashing) without relying on F_SETLEASE (which
                                    # unconditionally returns EAGAIN on some Linux container/network filesystems).
                                    if (
                                        _stat_sig(bak_fd) != sig_before
                                        or _hash_fd(bak_fd) != expected_hash
                                        or _stat_sig(bak_fd) != sig_before
                                    ):
                                        conflict_rel = rel
                                        raise FileExistsError(
                                            f"tracked target {rel!r} received concurrent write on original inode; "
                                            f"preserved backup at {bak_p}"
                                        )
                                    os.close(bak_fd)
                                    bak_fd = None
                                    tmp_p.unlink(missing_ok=True)
                                    bak_p.unlink(missing_ok=True)
                                except BaseException:
                                    if bak_fd is not None:
                                        try:
                                            os.close(bak_fd)
                                        except OSError:
                                            pass
                                    # Never restore/delete bak_p after linked_new OR link_eexist.
                                    # Otherwise restore bak_p -> dst_path only when dst_path is absent.
                                    if (
                                        not linked_new
                                        and not link_eexist
                                        and os.path.lexists(bak_p)
                                        and not os.path.lexists(dst_path)
                                    ):
                                        try:
                                            os.link(bak_p, dst_path, follow_symlinks=False)
                                            bak_p.unlink(missing_ok=True)
                                        except OSError:
                                            pass
                                    raise
                            else:
                                # Atomic no-overwrite install for untracked targets: if a file appeared
                                # concurrently, os.link raises FileExistsError (EEXIST) without clobbering it.
                                try:
                                    os.link(tmp_p, dst_path)
                                except FileExistsError:
                                    conflict_rel = rel
                                    raise
                                tmp_p.unlink(missing_ok=True)
                            installed_rels.add(rel)
                        except BaseException:
                            tmp_p.unlink(missing_ok=True)
                            raise
            except BaseException as exc:
                install_err = exc

        if patch_confirmed and install_err is None:
            for del_rel in normalized_deletes:
                try:
                    del_target = _assert_no_symlink_target(repo_root, del_rel)
                    del_target.unlink(missing_ok=True)
                except OSError:
                    pass
            # Non-destructively advance local HEAD & index to new_commit_sha.
            # Retry fetch across mirrors (skip backoff sleeps if termination signal arrived).
            try:
                for attempt in range(3):
                    for fetch_url in fetch_urls:
                        try:
                            proc = subprocess.run(
                                ["git", "-c", "http.version=HTTP/1.1", "fetch", "--no-tags", fetch_url, branch],
                                cwd=str(repo_root),
                                stdout=subprocess.PIPE,
                                stderr=subprocess.PIPE,
                                text=True,
                                timeout=60,
                                check=False,
                            )
                            if proc.returncode != 0:
                                last_sync_err = f"git fetch failed ({proc.returncode}): {proc.stderr.strip()}"
                                continue
                            fetched_sha = _git(["rev-parse", "FETCH_HEAD"], cwd=repo_root, check=True).stdout.strip()
                            if fetched_sha != new_commit_sha:
                                last_sync_err = (
                                    f"fetched SHA {fetched_sha[:9]} != expected {new_commit_sha[:9]}"
                                )
                                continue
                            anc = _git(
                                ["merge-base", "--is-ancestor", "HEAD", new_commit_sha],
                                cwd=repo_root,
                                check=False,
                            )
                            if anc.returncode == 1:
                                last_sync_err = f"local HEAD is not an ancestor of {new_commit_sha[:9]}"
                                continue
                            if anc.returncode != 0:
                                last_sync_err = (
                                    f"git merge-base --is-ancestor failed ({anc.returncode}): {anc.stderr.strip()}"
                                )
                                continue
                            _git(["reset", "--mixed", new_commit_sha], cwd=repo_root, check=True)
                            final_head = _git(["rev-parse", "HEAD"], cwd=repo_root, check=True).stdout.strip()
                            if final_head == new_commit_sha:
                                synced = True
                                break
                            last_sync_err = f"local HEAD after reset is {final_head[:9]} != {new_commit_sha[:9]}"
                        except BaseException as exc:
                            last_sync_err = str(exc)
                            continue
                    if synced or deferred:
                        break
                    if attempt < 2:
                        time.sleep(2 ** attempt)
            except BaseException as exc:
                last_sync_err = str(exc)

        # Build and emit recovery instructions to stderr BEFORE leaving signal-deferred scope
        # so even a signal arriving right at SIG_UNBLOCK can never suppress recovery output.
        # Never emit bulk `git checkout --` commands that could clobber concurrent local files.
        if patch_err is not None:
            if patch_uncertain:
                final_err_msg = (
                    f"Remote ref {tracker_repo}@{branch} PATCH to {new_commit_sha} had an uncertain "
                    f"outcome ({patch_err}) and ref verification failed. Verify remote ref with "
                    f"`git -C {shlex.quote(str(repo_root))} ls-remote origin refs/heads/{shlex.quote(branch)}`; "
                    f"if it advanced to {new_commit_sha}, inspect/back up or manually merge uninstalled "
                    f"target path(s) ({all_manifest_str}) first, then advance local HEAD with: {recovery_sync_cmd}"
                )
            else:
                final_err_msg = (
                    f"Remote ref {tracker_repo}@{branch} PATCH to {new_commit_sha} failed "
                    f"({patch_err}); immediate GET check saw old ref. Re-verify with "
                    f"`git -C {shlex.quote(str(repo_root))} ls-remote origin refs/heads/{shlex.quote(branch)}`; "
                    f"if remote unexpectedly advanced to {new_commit_sha}, inspect/back up or manually merge "
                    f"uninstalled target path(s) ({all_manifest_str}) first, then advance local HEAD with: "
                    f"{recovery_sync_cmd}"
                )
            try:
                print(f"[publish] ERROR: {final_err_msg}", file=sys.stderr, flush=True)
            except OSError:
                pass
        elif install_err is not None:
            uninstalled_rels = [rel for rel, _ in validated if rel not in installed_rels]
            uninstalled_str = ", ".join(repr(r) for r in uninstalled_rels)
            reason_prefix = (
                f"installing {conflict_rel!r} aborted to avoid overwriting a concurrent local file"
                if conflict_rel is not None
                else "installing artifacts into local repo failed"
            )
            final_err_msg = (
                f"Remote ref {tracker_repo}@{branch} was updated to {new_commit_sha}, "
                f"but {reason_prefix} ({install_err}). "
                f"Inspect and back up or manually merge every uninstalled target path ({uninstalled_str}) "
                f"first (do NOT run bulk git checkout over them), then advance local HEAD with: "
                f"{recovery_sync_cmd}"
            )
            try:
                print(f"[publish] ERROR: {final_err_msg}", file=sys.stderr, flush=True)
            except OSError:
                pass
        elif not synced:
            final_err_msg = (
                f"Remote ref {tracker_repo}@{branch} was updated to {new_commit_sha}, "
                f"but local tracker HEAD could not be synchronized ({last_sync_err}). "
                f"Recover manually with: {recovery_sync_cmd}"
            )
            try:
                print(f"[publish] ERROR: {final_err_msg}", file=sys.stderr, flush=True)
            except OSError:
                pass
        elif deferred:
            try:
                print(
                    f"[publish] interrupted after remote and local repo were synchronized to "
                    f"{new_commit_sha} (verify with: git -C {shlex.quote(str(repo_root))} rev-parse HEAD)",
                    file=sys.stderr,
                    flush=True,
                )
            except OSError:
                pass

    if deferred:
        if signal.SIGTERM in deferred:
            raise SystemExit(143)
        raise KeyboardInterrupt

    if patch_err is not None:
        assert final_err_msg is not None
        raise RuntimeError(final_err_msg) from patch_err

    if install_err is not None:
        assert final_err_msg is not None
        raise RuntimeError(final_err_msg) from install_err

    if not synced:
        assert final_err_msg is not None
        raise RuntimeError(final_err_msg)

    return new_commit_sha


class GitHubIssueClient:
    def __init__(self, repo: str, token: str) -> None:
        self.repo = repo
        self.base = f"https://api.github.com/repos/{repo}"
        self.headers = {
            "Authorization": f"Bearer {token}",
            "Accept": "application/vnd.github+json",
            "X-GitHub-Api-Version": "2022-11-28",
        }
        self._login: str | None = None

    def authenticated_login(self) -> str | None:
        if self._login is not None:
            return self._login
        resp = _api_request("GET", "https://api.github.com/user", self.headers, timeout=20)
        if resp.status_code == 200:
            self._login = str(resp.json().get("login") or "")
        return self._login

    def find_open_issue(
        self, title: str, marker: str | None = None, author: str | None = None
    ) -> dict[str, Any] | None:
        params: dict[str, Any] = {"state": "open", "per_page": 100}
        if author:
            params["creator"] = author
        issues = _iter_paginated(f"{self.base}/issues", self.headers, params=params)
        for item in issues:
            if "pull_request" in item:
                continue
            if author and (item.get("user") or {}).get("login") != author:
                continue
            if marker and marker in (item.get("body") or ""):
                return item
            if item.get("title") == title:
                return item
        return None

    def find_issue_by_marker(
        self, marker: str, state: str = "all", author: str | None = None
    ) -> dict[str, Any] | None:
        params: dict[str, Any] = {"state": state, "per_page": 100}
        if author:
            params["creator"] = author
        issues = _iter_paginated(f"{self.base}/issues", self.headers, params=params, max_pages=10)
        for item in issues:
            if "pull_request" in item:
                continue
            if author and (item.get("user") or {}).get("login") != author:
                continue
            if marker in (item.get("body") or ""):
                return item
        return None

    def create_issue(
        self, title: str, body: str, labels: list[str] | None = None
    ) -> dict[str, Any]:
        # Non-idempotent POST: never blind-retry (retries=1).
        payload: dict[str, Any] = {"title": title, "body": body}
        if labels:
            payload["labels"] = labels
        resp = _api_request("POST", f"{self.base}/issues", self.headers, json_body=payload, retries=1)
        if resp.status_code == 422 and labels:
            payload.pop("labels", None)
            resp = _api_request("POST", f"{self.base}/issues", self.headers, json_body=payload, retries=1)
        resp.raise_for_status()
        return resp.json()

    def update_issue_body(self, issue_number: int, body: str) -> dict[str, Any]:
        resp = _api_request(
            "PATCH", f"{self.base}/issues/{issue_number}", self.headers, json_body={"body": body}
        )
        resp.raise_for_status()
        return resp.json()

    def add_comment(self, issue_number: int, body: str) -> dict[str, Any]:
        # Non-idempotent POST: never blind-retry (retries=1).
        resp = _api_request(
            "POST",
            f"{self.base}/issues/{issue_number}/comments",
            self.headers,
            json_body={"body": body},
            retries=1,
        )
        resp.raise_for_status()
        return resp.json()

    def update_comment(self, comment_id: int, body: str) -> dict[str, Any]:
        resp = _api_request(
            "PATCH",
            f"{self.base}/issues/comments/{comment_id}",
            self.headers,
            json_body={"body": body},
        )
        resp.raise_for_status()
        return resp.json()

    def find_daily_comment(
        self, issue_number: int, comment_key: str, author: str | None = None
    ) -> dict[str, Any] | None:
        comments = _iter_paginated(
            f"{self.base}/issues/{issue_number}/comments", self.headers, params={"per_page": 100}
        )
        hidden_marker = f"<!-- mooncake-bench-tracker:daily:{comment_key} -->"
        legacy_marker = f"A/B Report — `{comment_key}`"
        for item in comments:
            if author and (item.get("user") or {}).get("login") != author:
                continue
            body = item.get("body") or ""
            if hidden_marker in body or legacy_marker in body:
                return item
        return None


def ensure_github_pages(tracker_repo: str, token: str) -> None:
    """Enable GitHub Pages from main:/docs ONLY when GET /pages returns 404."""
    url = f"https://api.github.com/repos/{tracker_repo}/pages"
    headers = {
        "Authorization": f"Bearer {token}",
        "Accept": "application/vnd.github+json",
        "X-GitHub-Api-Version": "2022-11-28",
    }
    resp = _api_request("GET", url, headers, timeout=20)
    if resp.status_code == 200:
        return
    if resp.status_code != 404:
        print(
            f"[publish] warning: GET /pages returned HTTP {resp.status_code}; skipping Pages creation",
            flush=True,
        )
        return
    create = _api_request(
        "POST",
        url,
        headers,
        json_body={"source": {"branch": "main", "path": "/docs"}},
        timeout=20,
    )
    if create.status_code in (200, 201, 204, 409):
        print(f"[publish] GitHub Pages enabled for {tracker_repo} (main:/docs)", flush=True)
    else:
        print(
            f"[publish] warning: could not enable GitHub Pages ({create.status_code}): {create.text[:200]}",
            flush=True,
        )


def publish_to_upstream_issue(
    cfg: dict[str, Any],
    month_str: str,
    tracking_body: str,
    daily_comment: str,
    token: str,
    regression_alert: tuple[str, str] | None = None,
    target_repo_override: str | None = None,
    date_str: str | None = None,
    alert_marker: str | None = None,
) -> dict[str, Any]:
    icfg = cfg["issue"]
    repo = target_repo_override or cfg["upstream"]["repo"]
    title = f"{icfg['title_prefix']} ({month_str})"
    labels = list(icfg.get("labels") or [])
    client = GitHubIssueClient(repo, token)
    me = client.authenticated_login()
    monthly_marker = f"<!-- mooncake-bench-tracker:monthly:{month_str} -->"

    existing = client.find_open_issue(title, marker=monthly_marker, author=me)
    if existing:
        issue_num = existing["number"]
        updated = client.update_issue_body(issue_num, tracking_body)
        tracking_url = updated["html_url"]
        print(f"[publish] updated rolling issue #{issue_num}: {tracking_url}", flush=True)
    else:
        try:
            created = client.create_issue(title, tracking_body, labels=labels)
        except Exception:
            # Re-query by marker before propagating in case POST succeeded server-side before timeout.
            rechecked = client.find_open_issue(title, marker=monthly_marker, author=me)
            if not rechecked:
                raise
            created = client.update_issue_body(rechecked["number"], tracking_body)
        issue_num = created["number"]
        tracking_url = created["html_url"]
        print(f"[publish] created rolling issue #{issue_num}: {tracking_url}", flush=True)

    existing_comment = (
        client.find_daily_comment(issue_num, date_str, author=me) if date_str else None
    )
    if existing_comment:
        comment = client.update_comment(existing_comment["id"], daily_comment)
        print(f"[publish] updated existing daily comment for {date_str}", flush=True)
    else:
        try:
            comment = client.add_comment(issue_num, daily_comment)
        except Exception:
            rechecked_c = (
                client.find_daily_comment(issue_num, date_str, author=me) if date_str else None
            )
            if not rechecked_c:
                raise
            comment = client.update_comment(rechecked_c["id"], daily_comment)

    result: dict[str, Any] = {
        "tracking_issue_number": issue_num,
        "tracking_issue_url": tracking_url,
        "comment_url": comment["html_url"],
    }

    if regression_alert is not None:
        alert_title, alert_body = regression_alert
        existing_alert = (
            client.find_issue_by_marker(alert_marker, state="all", author=me)
            if alert_marker
            else None
        )
        if existing_alert:
            updated_alert = client.update_issue_body(existing_alert["number"], alert_body)
            result["regression_issue_number"] = existing_alert["number"]
            result["regression_issue_url"] = updated_alert["html_url"]
            print(
                f"[publish] updated existing regression alert #{existing_alert['number']}: {updated_alert['html_url']}",
                flush=True,
            )
        else:
            try:
                alert = client.create_issue(alert_title, alert_body, labels=labels)
            except Exception:
                rechecked_a = (
                    client.find_issue_by_marker(alert_marker, state="all", author=me)
                    if alert_marker
                    else None
                )
                if not rechecked_a:
                    raise
                alert = client.update_issue_body(rechecked_a["number"], alert_body)
            result["regression_issue_number"] = alert["number"]
            result["regression_issue_url"] = alert["html_url"]
            print(
                f"[publish] created regression alert #{alert['number']}: {alert['html_url']}",
                flush=True,
            )
    return result
