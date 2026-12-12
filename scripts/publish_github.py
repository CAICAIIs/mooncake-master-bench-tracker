#!/usr/bin/env python3
"""Commit & push benchmark artifacts to the tracker repository, enable/maintain
GitHub Pages SVGs, and publish/update the rolling English GitHub Issue on
kvcache-ai/Mooncake.
"""

from __future__ import annotations

import os
import subprocess
from pathlib import Path
from typing import Any

import requests


def load_github_token(token_file: Path | None) -> str:
    env_tok = os.environ.get("GITHUB_TOKEN") or os.environ.get("GH_TOKEN")
    if env_tok:
        return env_tok.strip()
    if token_file and token_file.is_file():
        return token_file.read_text(encoding="utf-8").strip()
    raise RuntimeError(
        f"GitHub token not found in GITHUB_TOKEN/GH_TOKEN or {token_file}"
    )


def _git(cmd: list[str], cwd: Path, check: bool = True) -> subprocess.CompletedProcess[str]:
    proc = subprocess.run(
        ["git", *cmd],
        cwd=str(cwd),
        stdout=subprocess.PIPE,
        stderr=subprocess.PIPE,
        text=True,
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
    import time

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


def push_tracker_artifacts(
    repo_root: Path,
    cfg: dict[str, Any],
    commit_msg: str,
    token: str,
    dry_run: bool = False,
) -> str:
    """Publish modified/new files under history/, reports/, docs/ atomically to
    the tracker repository via GitHub Git Data REST API (with DCO sign-off),
    then align local HEAD to the new remote commit so the clone never diverges.
    """
    import base64

    tcfg = cfg["tracker"]
    signoff = (tcfg.get("signoff") or "").strip()
    full_msg = f"{commit_msg}\n\n{signoff}" if signoff else commit_msg

    # Collect modified / untracked files under artifact dirs before committing.
    porcelain = _git(
        ["status", "--porcelain", "--untracked-files=all", "--", "history", "reports", "docs"],
        cwd=repo_root,
    ).stdout
    rel_files: list[str] = []
    deleted_files: list[str] = []
    for line in porcelain.splitlines():
        if len(line) < 4:
            continue
        code = line[:2]
        path_str = line[3:].strip()
        if " -> " in path_str:
            old_p, new_p = path_str.split(" -> ", 1)
            deleted_files.append(old_p.strip('"'))
            path_str = new_p.strip('"')
        else:
            path_str = path_str.strip('"')
        if "D" in code:
            deleted_files.append(path_str)
        else:
            rel_files.append(path_str)

    if dry_run:
        local_sha = _git(["rev-parse", "HEAD"], cwd=repo_root).stdout.strip()
        print(
            f"[publish] dry-run: {len(rel_files)} modified/new file(s); skipping remote publish (HEAD={local_sha[:9]})",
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

    parent_commit_resp = _api_request("GET", f"{api_base}/git/commits/{parent_sha}", headers)
    parent_commit_resp.raise_for_status()
    base_tree_sha = parent_commit_resp.json()["tree"]["sha"]

    if not rel_files and not deleted_files:
        print(f"[publish] no artifact changes vs {tracker_repo}@{parent_sha[:9]}", flush=True)
        return parent_sha

    tree_entries: list[dict[str, Any]] = []
    for rel in sorted(set(rel_files)):
        fpath = repo_root / rel
        if not fpath.is_file():
            continue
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
    for rel in sorted(set(deleted_files)):
        tree_entries.append(
            {
                "path": rel,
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

    upd_resp = _api_request(
        "PATCH",
        f"{api_base}/git/refs/heads/{branch}",
        headers,
        json_body={"sha": new_commit_sha, "force": False},
    )
    upd_resp.raise_for_status()
    print(
        f"[publish] published {len(tree_entries)} artifact(s) via GitHub API -> {tracker_repo}@{new_commit_sha[:9]}",
        flush=True,
    )

    # Align local clone linearly with the remote commit so future runs stay clean.
    mirrors = list(tcfg.get("fetch_mirrors") or [])
    fetch_urls = [f"{m.rstrip('/')}/https://github.com/{tracker_repo}.git" for m in mirrors] + [
        f"https://github.com/{tracker_repo}.git"
    ]
    for fetch_url in fetch_urls:
        proc = subprocess.run(
            ["git", "-c", "http.version=HTTP/1.1", "fetch", "--no-tags", fetch_url, branch],
            cwd=str(repo_root),
            stdout=subprocess.PIPE,
            stderr=subprocess.PIPE,
            text=True,
            timeout=60,
            check=False,
        )
        if proc.returncode == 0:
            _git(["reset", "--hard", "FETCH_HEAD"], cwd=repo_root, check=False)
            break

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

    def find_open_issue_by_title(self, title: str) -> dict[str, Any] | None:
        resp = requests.get(
            f"{self.base}/issues",
            headers=self.headers,
            params={"state": "open", "per_page": 100},
            timeout=30,
        )
        resp.raise_for_status()
        for item in resp.json():
            if "pull_request" in item:
                continue
            if item.get("title") == title:
                return item
        return None

    def create_issue(
        self, title: str, body: str, labels: list[str] | None = None
    ) -> dict[str, Any]:
        payload: dict[str, Any] = {"title": title, "body": body}
        if labels:
            payload["labels"] = labels
        resp = requests.post(
            f"{self.base}/issues",
            headers=self.headers,
            json=payload,
            timeout=30,
        )
        # If custom labels aren't defined on upstream repo (422), retry without labels.
        if resp.status_code == 422 and labels:
            payload.pop("labels", None)
            resp = requests.post(
                f"{self.base}/issues",
                headers=self.headers,
                json=payload,
                timeout=30,
            )
        resp.raise_for_status()
        return resp.json()

    def update_issue_body(self, issue_number: int, body: str) -> dict[str, Any]:
        resp = requests.patch(
            f"{self.base}/issues/{issue_number}",
            headers=self.headers,
            json={"body": body},
            timeout=30,
        )
        resp.raise_for_status()
        return resp.json()

    def add_comment(self, issue_number: int, body: str) -> dict[str, Any]:
        resp = requests.post(
            f"{self.base}/issues/{issue_number}/comments",
            headers=self.headers,
            json={"body": body},
            timeout=30,
        )
        resp.raise_for_status()
        return resp.json()

    def update_comment(self, comment_id: int, body: str) -> dict[str, Any]:
        resp = requests.patch(
            f"{self.base}/issues/comments/{comment_id}",
            headers=self.headers,
            json={"body": body},
            timeout=30,
        )
        resp.raise_for_status()
        return resp.json()

    def find_daily_comment(self, issue_number: int, date_str: str) -> dict[str, Any] | None:
        resp = requests.get(
            f"{self.base}/issues/{issue_number}/comments",
            headers=self.headers,
            params={"per_page": 100},
            timeout=30,
        )
        resp.raise_for_status()
        marker = f"Daily A/B Report — `{date_str}`"
        for item in resp.json():
            if marker in (item.get("body") or ""):
                return item
        return None


def ensure_github_pages(tracker_repo: str, token: str) -> None:
    """Enable GitHub Pages from main:/docs if not already configured."""
    url = f"https://api.github.com/repos/{tracker_repo}/pages"
    headers = {
        "Authorization": f"Bearer {token}",
        "Accept": "application/vnd.github+json",
        "X-GitHub-Api-Version": "2022-11-28",
    }
    resp = requests.get(url, headers=headers, timeout=20)
    if resp.status_code == 200:
        return
    create = requests.post(
        url,
        headers=headers,
        json={"source": {"branch": "main", "path": "/docs"}},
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
) -> dict[str, Any]:
    icfg = cfg["issue"]
    repo = target_repo_override or cfg["upstream"]["repo"]
    title = f"{icfg['title_prefix']} ({month_str})"
    labels = list(icfg.get("labels") or [])
    client = GitHubIssueClient(repo, token)

    existing = client.find_open_issue_by_title(title)
    if existing:
        issue_num = existing["number"]
        updated = client.update_issue_body(issue_num, tracking_body)
        tracking_url = updated["html_url"]
        print(f"[publish] updated rolling issue #{issue_num}: {tracking_url}", flush=True)
    else:
        created = client.create_issue(title, tracking_body, labels=labels)
        issue_num = created["number"]
        tracking_url = created["html_url"]
        print(f"[publish] created rolling issue #{issue_num}: {tracking_url}", flush=True)

    existing_comment = client.find_daily_comment(issue_num, date_str) if date_str else None
    if existing_comment:
        comment = client.update_comment(existing_comment["id"], daily_comment)
        print(f"[publish] updated existing daily comment for {date_str}", flush=True)
    else:
        comment = client.add_comment(issue_num, daily_comment)
    result: dict[str, Any] = {
        "tracking_issue_number": issue_num,
        "tracking_issue_url": tracking_url,
        "comment_url": comment["html_url"],
    }

    if regression_alert is not None:
        alert_title, alert_body = regression_alert
        alert = client.create_issue(alert_title, alert_body, labels=labels)
        result["regression_issue_number"] = alert["number"]
        result["regression_issue_url"] = alert["html_url"]
        print(
            f"[publish] created regression alert #{alert['number']}: {alert['html_url']}",
            flush=True,
        )
    return result
