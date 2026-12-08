"""GitHub Releases を使った最新版チェック・SHA-256検証・ワンクリック更新。"""

import hashlib
import json
import ntpath
import os
import re
import shlex
import ssl
import subprocess
import sys
import tempfile
import urllib.error
import urllib.request
import zipfile
from pathlib import Path

from version import APP_VERSION, GITHUB_REPO

try:
    from .constants import LOG_DIR
except Exception:
    LOG_DIR = Path.home() / "Documents" / "抽選申込ツール" / "logs"


USER_AGENT = "softtennis-automation-updater"


def parse_version(version_str):
    raw = str(version_str or "").strip().lstrip("vV")
    nums = [int(part) for part in re.findall(r"\d+", raw)[:4]]
    while len(nums) < 3:
        nums.append(0)
    return tuple(nums)


def is_newer_version(latest_version, current_version=APP_VERSION):
    return parse_version(latest_version) > parse_version(current_version)


def platform_key(sys_platform=None):
    plat = sys_platform or sys.platform
    if plat == "darwin":
        return "macos"
    if plat == "win32":
        return "windows"
    return "linux"


def _github_headers(token="", accept="application/vnd.github+json"):
    headers = {
        "User-Agent": USER_AGENT,
        "Accept": accept,
    }
    tok = str(token or "").strip()
    if tok:
        headers["Authorization"] = f"Bearer {tok}"
    return headers


def _build_ssl_context():
    try:
        import certifi

        return ssl.create_default_context(cafile=certifi.where())
    except Exception:
        pass
    mac_ca = Path("/etc/ssl/cert.pem")
    if mac_ca.exists():
        return ssl.create_default_context(cafile=str(mac_ca))
    return ssl.create_default_context()


def _http_get_bytes(url, *, token="", accept="application/vnd.github+json", timeout=15):
    req = urllib.request.Request(url, headers=_github_headers(token=token, accept=accept))
    with urllib.request.urlopen(req, timeout=timeout, context=_build_ssl_context()) as resp:
        return resp.read()


def parse_release_payload(
    release_json,
    manifest_json=None,
    *,
    current_version=APP_VERSION,
    target_platform=None,
):
    plat = target_platform or platform_key()
    tag_name = str(release_json.get("tag_name") or "").strip()
    latest_version = tag_name.lstrip("vV") or str(release_json.get("name") or "").strip()
    release_notes = str(release_json.get("body") or "").strip()
    html_url = str(release_json.get("html_url") or "").strip()
    assets = release_json.get("assets") or []

    expected_filename = ""
    expected_sha256 = ""
    if isinstance(manifest_json, dict):
        plat_info = (manifest_json.get("assets") or {}).get(plat) or {}
        expected_filename = str(plat_info.get("filename") or "").strip()
        expected_sha256 = str(plat_info.get("sha256") or "").strip().lower()

    matched_asset = None
    if expected_filename:
        for asset in assets:
            if asset.get("name") == expected_filename:
                matched_asset = asset
                break

    if matched_asset is None:
        plat_tokens = ("macos", "mac", "darwin") if plat == "macos" else ("windows", "win")
        for asset in assets:
            name = str(asset.get("name") or "").lower()
            if name.endswith(".zip") and any(tok in name for tok in plat_tokens):
                matched_asset = asset
                break

    asset_name = str(matched_asset.get("name") or "") if matched_asset else ""
    download_url = ""
    if matched_asset:
        # API URL (Accept: application/octet-stream) works for both public and private token-auth repos.
        download_url = str(
            matched_asset.get("url")
            or matched_asset.get("browser_download_url")
            or ""
        )
        if not expected_sha256:
            digest = str(matched_asset.get("digest") or "").strip().lower()
            if digest.startswith("sha256:"):
                expected_sha256 = digest.split(":", 1)[1]

    has_update = bool(latest_version) and is_newer_version(latest_version, current_version)
    return {
        "ok": True,
        "has_update": has_update,
        "current_version": current_version,
        "latest_version": latest_version or current_version,
        "tag_name": tag_name,
        "release_notes": release_notes,
        "html_url": html_url,
        "platform": plat,
        "asset_name": asset_name,
        "download_url": download_url,
        "sha256": expected_sha256,
    }


def check_for_updates(github_repo=GITHUB_REPO, token="", current_version=APP_VERSION):
    repo = str(github_repo or "").strip() or GITHUB_REPO
    api_url = f"https://api.github.com/repos/{repo}/releases/latest"
    try:
        raw = _http_get_bytes(api_url, token=token)
        release_json = json.loads(raw.decode("utf-8"))
    except urllib.error.HTTPError as exc:
        if exc.code == 404:
            return {
                "ok": True,
                "has_update": False,
                "current_version": current_version,
                "latest_version": current_version,
                "message": "公開済みのリリースがまだありません。",
            }
        if exc.code in {401, 403}:
            return {
                "ok": False,
                "message": f"GitHub API 認証または制限エラー (HTTP {exc.code})。Privateリポジトリの場合は設定のGitHubトークンを確認してください。",
            }
        return {"ok": False, "message": f"リリース確認に失敗しました (HTTP {exc.code})"}
    except Exception as exc:
        return {"ok": False, "message": f"リリース確認に失敗しました: {exc}"}

    manifest_json = None
    for asset in release_json.get("assets") or []:
        if asset.get("name") == "manifest.json":
            manifest_url = asset.get("url") or asset.get("browser_download_url")
            if manifest_url:
                try:
                    m_raw = _http_get_bytes(
                        manifest_url,
                        token=token,
                        accept="application/octet-stream",
                    )
                    manifest_json = json.loads(m_raw.decode("utf-8"))
                except Exception:
                    manifest_json = None
            break

    return parse_release_payload(
        release_json,
        manifest_json=manifest_json,
        current_version=current_version,
    )


def verify_sha256(file_path, expected_sha256):
    expected = str(expected_sha256 or "").strip().lower()
    if not expected:
        return ""
    hasher = hashlib.sha256()
    with Path(file_path).open("rb") as f:
        for chunk in iter(lambda: f.read(65536), b""):
            hasher.update(chunk)
    actual = hasher.hexdigest().lower()
    if actual != expected:
        raise ValueError(
            f"SHA-256 チェックサムが一致しません (expected={expected[:12]}..., actual={actual[:12]}...)"
        )
    return actual


def download_and_prepare_update(download_url, expected_sha256="", token="", dest_dir=None):
    if not download_url:
        raise ValueError("ダウンロードURLが空です。")
    target_dir = Path(dest_dir) if dest_dir else Path(tempfile.mkdtemp(prefix="chussen_update_"))
    target_dir.mkdir(parents=True, exist_ok=True)
    zip_path = target_dir / "update_package.zip"

    req = urllib.request.Request(
        download_url,
        headers=_github_headers(token=token, accept="application/octet-stream"),
    )
    with urllib.request.urlopen(
        req,
        timeout=120,
        context=_build_ssl_context(),
    ) as resp, zip_path.open("wb") as out:
        while True:
            chunk = resp.read(65536)
            if not chunk:
                break
            out.write(chunk)

    verify_sha256(zip_path, expected_sha256)
    return zip_path


def is_macos_translocated(path):
    """macOS App Translocation 配下で起動されているか判定する。"""
    return "apptranslocation" in str(path).lower()


def resolve_macos_update_target(
    app_bundle,
    *,
    applications_dir=Path("/Applications"),
    home_dir=None,
):
    """更新先の .app パスと再配置フラグを返す。"""
    bundle_path = Path(app_bundle)
    parent = bundle_path.parent
    needs_relocate = is_macos_translocated(bundle_path) or not os.access(str(parent), os.W_OK)
    if needs_relocate:
        apps_dir = Path(applications_dir)
        if apps_dir.exists() and os.access(str(apps_dir), os.W_OK):
            return (apps_dir / "抽選ツール.app", True)
        base_home = Path(home_dir) if home_dir is not None else Path.home()
        return (base_home / "Applications" / "抽選ツール.app", True)
    return (bundle_path, False)


def _ps_single_quote(value):
    """PowerShell 用のシングルクォート文字列にエスケープする。"""
    return "'" + str(value).replace("'", "''") + "'"


def build_macos_update_script(pid, pkg, stage_dir, target_app, log_path):
    """macOS 用の自己置換・再起動 bash スクリプトを生成する。"""
    pkg_q = shlex.quote(str(pkg))
    stage_q = shlex.quote(str(stage_dir))
    target_path = Path(target_app)
    target_q = shlex.quote(str(target_path))
    target_parent_q = shlex.quote(str(target_path.parent))
    log_path_obj = Path(log_path)
    log_q = shlex.quote(str(log_path_obj))
    log_parent_q = shlex.quote(str(log_path_obj.parent))

    return (
        "#!/usr/bin/env bash\n"
        "set -euo pipefail\n"
        f"mkdir -p {log_parent_q}\n"
        f"LOG_FILE={log_q}\n"
        "exec >> \"$LOG_FILE\" 2>&1\n"
        f"PID={int(pid)}\n"
        "echo \"[updater] $(date '+%Y-%m-%d %H:%M:%S') start pid=$PID\"\n"
        "while kill -0 \"$PID\" 2>/dev/null; do sleep 0.3; done\n"
        "sleep 0.5\n"
        f"PKG={pkg_q}\n"
        f"STAGE_DIR={stage_q}\n"
        f"TARGET={target_q}\n"
        f"TARGET_PARENT={target_parent_q}\n"
        "BACKUP=\"${TARGET}.bak\"\n"
        "echo \"[updater] extracting $PKG -> $STAGE_DIR\"\n"
        "rm -rf \"$STAGE_DIR\"\n"
        "mkdir -p \"$STAGE_DIR\"\n"
        "ditto -x -k \"$PKG\" \"$STAGE_DIR\"\n"
        "NEW_APP=$(find \"$STAGE_DIR\" -maxdepth 3 -name '*.app' -print | awk 'NR==1{print}')\n"
        "if [ -z \"$NEW_APP\" ]; then\n"
        "  echo \"[updater] ERROR: .app bundle not found in $STAGE_DIR\"\n"
        "  exit 1\n"
        "fi\n"
        "mkdir -p \"$TARGET_PARENT\"\n"
        "rm -rf \"$BACKUP\"\n"
        "if [ -e \"$TARGET\" ]; then\n"
        "  echo \"[updater] backing up $TARGET -> $BACKUP\"\n"
        "  mv \"$TARGET\" \"$BACKUP\"\n"
        "fi\n"
        "echo \"[updater] installing $NEW_APP -> $TARGET\"\n"
        "if ! ditto \"$NEW_APP\" \"$TARGET\"; then\n"
        "  echo \"[updater] ERROR: ditto copy failed, restoring backup\"\n"
        "  rm -rf \"$TARGET\"\n"
        "  if [ -e \"$BACKUP\" ]; then\n"
        "    mv \"$BACKUP\" \"$TARGET\" || true\n"
        "  fi\n"
        "  exit 1\n"
        "fi\n"
        "rm -rf \"$BACKUP\"\n"
        "rm -rf \"$STAGE_DIR\"\n"
        "echo \"[updater] launching $TARGET\"\n"
        "open -n \"$TARGET\" || open \"$TARGET\"\n"
    )


def build_windows_update_script(pid, new_root, app_dir, log_path):
    """Windows 用の自己置換・再起動 PowerShell スクリプトを生成する。"""
    src_q = _ps_single_quote(str(new_root))
    dst_q = _ps_single_quote(str(app_dir))
    log_q = _ps_single_quote(str(log_path))
    exe_q = _ps_single_quote(ntpath.join(str(app_dir), "抽選ツール.exe"))

    return (
        f"$pidToWait = {int(pid)}\n"
        f"$logFile = {log_q}\n"
        "$logDir = Split-Path -Parent $logFile\n"
        "if (-not (Test-Path $logDir)) { New-Item -ItemType Directory -Path $logDir -Force | Out-Null }\n"
        "Add-Content -Path $logFile -Value (\"[updater] start pid=\" + $pidToWait) -Encoding UTF8\n"
        "while (Get-Process -Id $pidToWait -ErrorAction SilentlyContinue) { Start-Sleep -Milliseconds 300 }\n"
        "Start-Sleep -Milliseconds 500\n"
        f"$src = {src_q}\n"
        f"$dst = {dst_q}\n"
        f"$exePath = {exe_q}\n"
        "try {\n"
        "    Add-Content -Path $logFile -Value (\"[updater] copying \" + $src + \" -> \" + $dst) -Encoding UTF8\n"
        "    Copy-Item -Path (Join-Path $src '*') -Destination $dst -Recurse -Force\n"
        "    Add-Content -Path $logFile -Value (\"[updater] launching \" + $exePath) -Encoding UTF8\n"
        "    Start-Process -FilePath $exePath\n"
        "} catch {\n"
        "    Add-Content -Path $logFile -Value (\"[updater] ERROR: \" + $_.Exception.Message) -Encoding UTF8\n"
        "    exit 1\n"
        "}\n"
    )


def apply_update_and_restart(zip_path):
    pkg = Path(zip_path).resolve()
    if not pkg.exists():
        raise FileNotFoundError(f"更新パッケージが見つかりません: {pkg}")

    if not getattr(sys, "frozen", False):
        return {
            "ok": True,
            "restarting": False,
            "zip_path": str(pkg),
            "message": f"開発環境（ソース実行中）のため自動置換はスキップしました。\n取得済み: {pkg}",
        }

    LOG_DIR.mkdir(parents=True, exist_ok=True)
    log_path = LOG_DIR / "updater.log"
    pid = os.getpid()
    if sys.platform == "darwin":
        # sys.executable -> .../抽選ツール.app/Contents/MacOS/抽選ツール
        app_bundle = Path(sys.executable).resolve().parents[2]
        if app_bundle.suffix != ".app":
            raise RuntimeError(f"macOS .app バンドルを特定できません: {app_bundle}")
        target_app, relocated = resolve_macos_update_target(app_bundle)
        stage_dir = pkg.parent / "extracted"
        script_path = pkg.parent / "apply_update.sh"
        script_content = build_macos_update_script(
            pid,
            pkg,
            stage_dir,
            target_app,
            log_path,
        )
        script_path.write_text(script_content, encoding="utf-8")
        os.chmod(script_path, 0o755)
        subprocess.Popen(
            ["/bin/bash", str(script_path)],
            start_new_session=True,
            stdout=subprocess.DEVNULL,
            stderr=subprocess.DEVNULL,
        )
        res = {
            "ok": True,
            "restarting": True,
            "target": str(target_app),
            "relocated": relocated,
            "log_path": str(log_path),
        }
        if relocated:
            res["message"] = (
                f"新しいバージョンを {target_app} に配置して再起動します。"
                "（次回以降はここから起動してください）"
            )
        return res

    if sys.platform == "win32":
        app_dir = Path(sys.executable).resolve().parent
        stage_dir = pkg.parent / "extracted"
        if stage_dir.exists():
            import shutil

            shutil.rmtree(stage_dir)
        with zipfile.ZipFile(pkg, "r") as zf:
            zf.extractall(stage_dir)
        exe_candidates = list(stage_dir.rglob("抽選ツール.exe"))
        if not exe_candidates:
            raise RuntimeError("更新ZIP内に 抽選ツール.exe が見つかりません。")
        new_root = exe_candidates[0].parent
        script_path = pkg.parent / "apply_update.ps1"
        script_content = build_windows_update_script(
            pid,
            new_root,
            app_dir,
            log_path,
        )
        script_path.write_text(script_content, encoding="utf-8-sig")
        subprocess.Popen(
            ["powershell", "-ExecutionPolicy", "Bypass", "-File", str(script_path)],
            creationflags=getattr(subprocess, "DETACHED_PROCESS", 0) | getattr(subprocess, "CREATE_NEW_PROCESS_GROUP", 0),
            stdout=subprocess.DEVNULL,
            stderr=subprocess.DEVNULL,
        )
        return {
            "ok": True,
            "restarting": True,
            "target": str(app_dir),
            "log_path": str(log_path),
        }

    return {
        "ok": True,
        "restarting": False,
        "zip_path": str(pkg),
        "message": f"このOSでは自動置換に未対応です。手動で展開してください: {pkg}",
    }
