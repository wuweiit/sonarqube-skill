#!/usr/bin/env python3
"""SonarQube API 客户端。通过子命令调用 API，输出精简 JSON。"""
import argparse, json, os, re, subprocess, sys, time
from functools import lru_cache
from urllib.error import HTTPError, URLError
from urllib.parse import urlencode, quote
from urllib.request import Request, urlopen

from config_loader import load_config

_CONFIG = load_config()
_BASE = _CONFIG["sonar_endpoint"]
_TOKEN = _CONFIG["sonar_token"]

# ---------- HTTP ----------

def _get(path, params=None):
    url = f"{_BASE}{path}"
    if params:
        params = {k: v for k, v in params.items() if v is not None and v != ""}
        if params:
            url = f"{url}?{urlencode(params)}"
    req = Request(url, headers={"Authorization": f"Bearer {_TOKEN}", "Accept": "application/json"})
    for attempt in range(3):
        try:
            with urlopen(req, timeout=30) as resp:
                return json.loads(resp.read().decode("utf-8"))
        except HTTPError as e:
            body = e.read().decode("utf-8", errors="ignore")
            if e.code in (502, 503, 504) and attempt < 2:
                time.sleep(attempt + 1)
                continue
            return {"_error": True, "status": e.code, "message": body}
        except URLError as e:
            if attempt < 2:
                time.sleep(attempt + 1)
                continue
            return {"_error": True, "message": str(e)}
    return {"_error": True, "message": "unknown error"}

def _url(project, branch="", pr=""):
    if not project: return ""
    u = f"{_BASE}/dashboard?id={quote(project, safe='')}"
    if pr: u += f"&pullRequest={quote(pr, safe='')}"
    elif branch: u += f"&branch={quote(branch, safe='')}"
    return u

# ---------- 项目信息（带缓存） ----------

@lru_cache(1)
def _git_branch():
    try:
        r = subprocess.run(["git", "branch", "--show-current"], capture_output=True, text=True, timeout=10)
        return r.stdout.strip()
    except Exception:
        return ""

@lru_cache(1)
def _project_key(pom="pom.xml"):
    if not os.path.exists(pom): return ""
    try:
        with open(pom, "r", encoding="utf-8") as f:
            c = re.sub(r"<parent>.*?</parent>", "", f.read(), flags=re.DOTALL)
        m = re.search(r"<artifactId>([^<]+)</artifactId>", c)
        if not m: return ""
        a = m.group(1).strip()
        return a[:-6] if a.endswith("-cloud") else a
    except Exception:
        return ""

def _pr_id(project, branch):
    if not project or not branch: return ""
    data = _get("/api/project_pull_requests/list", {"project": project})
    if data.get("_error"): return ""
    matched = [pr for pr in data.get("pullRequests", []) if pr.get("branch") == branch]
    if not matched:
        return ""
    matched.sort(key=lambda x: int(x.get("key", 0)), reverse=True)
    return str(matched[0].get("key") or "")

def _resolve(args):
    b = getattr(args, "branch", None) or _git_branch()
    p = getattr(args, "project", None) or _project_key()
    pr = _pr_id(p, b) if p and b else ""
    return p, b, pr

def _key_params(project, branch, pr_id):
    if pr_id:
        return {"projectKey": project, "pullRequest": pr_id}
    return {"projectKey": project, "branch": branch}

# ---------- 各子命令 ----------

def cmd_project_info(args):
    p, b, pr = _resolve(args)
    return {"branch": b, "projectKey": p, "pullRequest": pr or None,
            "dashboardUrl": _url(p, b, pr)}

def cmd_qualitygate(args):
    if not args.project: return {"_error": True, "message": "--project 不能为空"}
    data = _get("/api/qualitygates/project_status", {"projectKey": args.project, "branch": args.branch})
    if data.get("_error"): return data
    ps = data.get("projectStatus", {})
    return {"status": ps.get("status"),
            "failedConditions": [
                {"metric": c.get("metricKey"), "actual": c.get("actualValue"),
                 "threshold": c.get("errorThreshold"), "comparator": c.get("comparator")}
                for c in ps.get("conditions", []) if c.get("status") == "ERROR"
            ]}

def cmd_issues(args):
    if not args.project: return {"_error": True, "message": "--project 不能为空"}
    data = _get("/api/issues/search", {
        "componentKeys": args.project, "branch": args.branch,
        "types": args.types, "statuses": args.statuses, "severities": args.severities,
        "ps": args.ps, "p": args.page, "s": "SEVERITY", "asc": "false",
    })
    if data.get("_error"): return data
    return {"total": data.get("total", 0), "page": data.get("p", 1), "pageSize": data.get("ps", 100),
            "issues": [
                {"key": i.get("key"), "rule": i.get("rule"), "severity": i.get("severity"),
                 "type": i.get("type"), "component": i.get("component", "").split(":")[-1],
                 "line": i.get("line"), "message": i.get("message"), "status": i.get("status")}
                for i in data.get("issues", [])
            ]}

def cmd_rule(args):
    if not args.key: return {"_error": True, "message": "--key 不能为空"}
    data = _get("/api/rules/show", {"key": args.key})
    if data.get("_error"): return data
    r = data.get("rule", {})
    desc = re.sub(r"<[^>]+>", "", r.get("mdDesc") or r.get("htmlDesc") or "")
    desc = re.sub(r"\n{3,}", "\n\n", desc).strip()
    return {"key": r.get("key"), "name": r.get("name"), "type": r.get("type"),
            "severity": r.get("severity"), "lang": r.get("langName"),
            "description": desc[:1500]}

def cmd_measures(args):
    if not args.project: return {"_error": True, "message": "--project 不能为空"}
    data = _get("/api/measures/component",
                {"component": args.project, "branch": args.branch, "metricKeys": args.metrics})
    if data.get("_error"): return data
    return {m["metric"]: m.get("value") for m in data.get("component", {}).get("measures", [])}

def cmd_branches(args):
    if not args.project: return {"_error": True, "message": "--project 不能为空"}
    data = _get("/api/project_branches/list", {"project": args.project})
    if data.get("_error"): return data
    return {"branches": [
        {"name": b.get("name"), "isMain": b.get("isMain"),
         "status": b.get("status", {}).get("qualityGateStatus")}
        for b in data.get("branches", [])
    ]}

def cmd_pull_requests(args):
    if not args.project: return {"_error": True, "message": "--project 不能为空"}
    data = _get("/api/project_pull_requests/list", {"project": args.project})
    if data.get("_error"): return data
    return {"pullRequests": [
        {"key": pr.get("key"), "title": pr.get("title"),
         "branch": pr.get("branch"), "base": pr.get("base"),
         "status": pr.get("status", {}).get("qualityGateStatus")}
        for pr in data.get("pullRequests", [])
    ]}

def cmd_sonar_pr(args):
    p, b, pr = _resolve(args)
    if not p: return {"_error": True, "message": "无法从 pom.xml 获取 artifactId，请通过 --project 指定"}
    if not b: return {"_error": True, "message": "无法获取当前 git 分支"}
    if not pr: return {"_error": True, "message": f"SonarQube 中未找到分支 '{b}' 对应的 PR"}
    return {"branch": b, "projectKey": p, "pullRequest": pr}

def cmd_report(args):
    p, b, pr = _resolve(args)
    if not p: return {"_error": True, "message": "无法从 pom.xml 获取 artifactId，请通过 --project 指定"}
    if args.mr and not pr: return {"_error": True, "message": f"SonarQube 中未找到分支 '{b}' 对应的 PR"}

    params = _key_params(p, b, pr)

    # 质量阈
    qg = _get("/api/qualitygates/project_status", params)
    qg_ok = not qg.get("_error")
    qs = qg.get("projectStatus", {})
    failed = [{"metric": c.get("metricKey"), "actual": c.get("actualValue"),
               "threshold": c.get("errorThreshold")}
              for c in qs.get("conditions", []) if c.get("status") == "ERROR"]

    # 度量
    meas = {}
    meas_params = {"component": p, "pullRequest": pr} if pr else {"component": p, "branch": b}
    meas_params["metricKeys"] = "bugs,vulnerabilities,code_smells,coverage,duplicated_lines_density,sqale_index"
    meas_data = _get("/api/measures/component", meas_params)
    if not meas_data.get("_error"):
        meas = {m["metric"]: m.get("value")
                for m in meas_data.get("component", {}).get("measures", [])}

    # 问题
    issue_params = {
        "componentKeys": p, "types": "BUG,VULNERABILITY,CODE_SMELL",
        "statuses": "OPEN,CONFIRMED,REOPENED", "severities": "BLOCKER,CRITICAL,MAJOR",
        "ps": args.limit, "p": 1, "s": "SEVERITY", "asc": "false",
    }
    issue_params.update({"pullRequest": pr} if pr else {"branch": b})
    iss_data = _get("/api/issues/search", issue_params)
    issues = []
    if not iss_data.get("_error"):
        for it in iss_data.get("issues", []):
            issues.append({
                "key": it.get("key"), "rule": it.get("rule"), "severity": it.get("severity"),
                "type": it.get("type"), "component": it.get("component", "").split(":")[-1],
                "line": it.get("line"), "message": it.get("message"),
            })

    return {"branch": b, "pullRequest": pr or None, "projectKey": p,
            "dashboardUrl": _url(p, b, pr),
            "qualityGate": {"status": qs.get("status") if qg_ok else "UNKNOWN",
                            "failed": failed},
            "measures": meas,
            "totalIssues": iss_data.get("total", 0) if not iss_data.get("_error") else 0,
            "topIssues": issues}

# ---------- 入口 ----------

HANDLERS = {
    "project-info": cmd_project_info, "qualitygate": cmd_qualitygate,
    "issues": cmd_issues, "rule": cmd_rule, "measures": cmd_measures,
    "branches": cmd_branches, "pull-requests": cmd_pull_requests,
    "report": cmd_report, "sonar-pr": cmd_sonar_pr,
}

def main():
    p = argparse.ArgumentParser(prog="sonar_client")
    s = p.add_subparsers(dest="cmd", required=True)

    s.add_parser("project-info")

    a = s.add_parser("qualitygate"); a.add_argument("--project", required=True); a.add_argument("--branch")

    a = s.add_parser("issues"); a.add_argument("--project", required=True); a.add_argument("--branch")
    a.add_argument("--types", default="BUG,VULNERABILITY,CODE_SMELL")
    a.add_argument("--statuses", default="OPEN,CONFIRMED,REOPENED")
    a.add_argument("--severities", default="BLOCKER,CRITICAL,MAJOR")
    a.add_argument("--ps", type=int, default=50); a.add_argument("--page", type=int, default=1)

    a = s.add_parser("rule"); a.add_argument("--key", required=True)

    a = s.add_parser("measures"); a.add_argument("--project", required=True); a.add_argument("--branch")
    a.add_argument("--metrics", default="bugs,vulnerabilities,code_smells,coverage,duplicated_lines_density")

    a = s.add_parser("branches"); a.add_argument("--project", required=True)

    a = s.add_parser("pull-requests"); a.add_argument("--project", required=True)

    a = s.add_parser("report"); a.add_argument("--project"); a.add_argument("--branch")
    a.add_argument("--mr", action="store_true"); a.add_argument("--limit", type=int, default=30)

    a = s.add_parser("sonar-pr"); a.add_argument("--project"); a.add_argument("--branch")

    args = p.parse_args()
    handler = HANDLERS[args.cmd]
    print(json.dumps(handler(args), ensure_ascii=False, indent=2))

if __name__ == "__main__":
    main()