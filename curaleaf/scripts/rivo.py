#!/usr/bin/env python3
import os, sys, json, csv, calendar, datetime, time
from pathlib import Path
import requests
from dotenv import load_dotenv
import pandas as pd

# --- Constants & Paths ---
# Use relative paths from script location (works locally and in GitHub Actions)
SCRIPT_DIR = Path(__file__).parent.resolve()
# Go up from scripts/ to curaleaf/
ROOT = SCRIPT_DIR.parent
SCRIPTS = ROOT / "scripts"
DATA = ROOT / "data"
EXPORTS = ROOT / "exports"
LOGS = ROOT / "logs"
CONFIG_PATH = ROOT / "config.json"
ENV_PATH = ROOT / ".env"
LOGS = ROOT / "logs"
CONFIG_PATH = ROOT / "config.json"
ENV_PATH = ROOT / ".env"

API_BASE = "https://api.everhour.com"
PROJECTS_EP = f"{API_BASE}/projects"

def log(msg: str):
    LOGS.mkdir(parents=True, exist_ok=True)
    line = f"{datetime.datetime.now().isoformat()} | {msg}\n"
    sys.stdout.write(line)
    sys.stdout.write(line)
    sys.stdout.flush()
    with open(LOGS / "rivo.log", "a") as f:
        f.write(line)

def month_bounds(d: datetime.date):
    first = d.replace(day=1)
    last = d.replace(day=calendar.monthrange(d.year, d.month)[1])
    return first, last

def iso(d: datetime.date): return d.strftime("%Y-%m-%d")

def load_config():
    if not CONFIG_PATH.exists():
        raise FileNotFoundError(f"Missing {CONFIG_PATH}")
    return json.loads(CONFIG_PATH.read_text())

def load_env():
    if not ENV_PATH.exists():
        raise FileNotFoundError(f"Missing {ENV_PATH}")
    load_dotenv(ENV_PATH)
    key = os.getenv("EVERHOUR_API_KEY")
    if not key:
        raise ValueError("EVERHOUR_API_KEY not set in .env")
    return key

def get_slack_webhook():
    """Returns Slack webhook URL if set, None otherwise"""
    if ENV_PATH.exists():
        load_dotenv(ENV_PATH, override=True)
    webhook = os.getenv("SLACK_WEBHOOK_URL")
    return webhook

def get_project_id(api_key: str, project_name: str) -> str:
    headers = {"X-Api-Key": api_key}
    page = 1
    found = None
    while True:
        r = requests.get(PROJECTS_EP, headers=headers, params={"page": page})
        if r.status_code != 200:
            raise RuntimeError(f"/projects error {r.status_code}: {r.text}")
        projects = r.json()
        if not projects:
            break
        for p in projects:
            if p.get("name","").strip().lower() == project_name.strip().lower():
                found = p.get("id")
                break
        if found:
            break
        page += 1
        time.sleep(0.1)
    if not found:
        raise ValueError(f'Project "{project_name}" not found in Everhour projects.')
    return found

def fetch_time_this_month(api_key: str, project_id: str):
    headers = {"X-Api-Key": api_key, "Content-Type": "application/json"}
    today = datetime.date.today()
    first = today.replace(day=1)
    time_url = f"{API_BASE}/projects/{project_id}/time"
    params = {"from": iso(first), "to": iso(today)}
    log(f"Fetching time from: {time_url} with params: {params}")
    r = requests.get(time_url, headers=headers, params=params)
    if r.status_code != 200:
        raise RuntimeError(f"Time endpoint error {r.status_code} for {time_url}: {r.text}")
    return r.json(), first, today

def aggregate_hours(rows):
    df = pd.DataFrame(rows)
    if df.empty:
        return 0.0, df
    hours = 0.0
    if "time" in df.columns:
        hours = float(df["time"].fillna(0).astype(float).sum()) / 3600.0
    elif "hours" in df.columns:
        hours = float(df["hours"].fillna(0).astype(float).sum())
    else:
        numeric_cols = [c for c in df.columns if c.lower() in ("hours","duration","time_spent")]
        if numeric_cols:
            hours = float(df[numeric_cols[0]].fillna(0).astype(float).sum())
        else:
            hours = 0.0
    return hours, df

def pacing_summary(actual_hours: float, monthly_budget: float, today: datetime.date):
    days_in_month = calendar.monthrange(today.year, today.month)[1]
    elapsed = today.day
    pace_target = monthly_budget * (elapsed / days_in_month)
    variance = actual_hours - pace_target
    pct_used = (actual_hours / monthly_budget * 100.0) if monthly_budget > 0 else 0
    pct_of_pace = (actual_hours / pace_target * 100.0) if pace_target > 0 else 0
    return {
        "actual_hours": round(actual_hours, 2),
        "monthly_budget": monthly_budget,
        "elapsed_days": elapsed,
        "days_in_month": days_in_month,
        "pace_target_hours": round(pace_target, 2),
        "variance_hours": round(variance, 2),
        "pct_used_of_budget": round(pct_used, 1),
        "pct_of_pace": round(pct_of_pace, 1),
    }

def send_slack_notification(webhook_url: str, summary: dict, first: datetime.date, today: datetime.date, csv_path: Path, summary_path: Path):
    pct_of_pace = summary['pct_of_pace']
    if pct_of_pace >= 100:
        status_emoji = "✅"
    elif pct_of_pace >= 80:
        status_emoji = "⚠️"
    else:
        status_emoji = "🔴"
    variance = summary['variance_hours']
    variance_text = f"+{variance}" if variance >= 0 else f"{variance}"
    simple_text_lines = [
        f"{status_emoji} Rivo • Curaleaf Retainer • {today.strftime('%Y-%m-%d')}",
        f"Month window: {iso(first)} → {iso(today)}",
        f"Actual hours: {summary['actual_hours']} hrs",
        f"Monthly budget: {summary['monthly_budget']} hrs",
        f"Elapsed: {summary['elapsed_days']}/{summary['days_in_month']} days",
        f"Pace target (to date): {summary['pace_target_hours']} hrs",
        f"Variance: {variance_text} hrs ({summary['pct_of_pace']}% of pace)",
        f"Budget used: {summary['pct_used_of_budget']}%"
    ]
    payload = {
        "channel": "cl_tracking",
        "text": "\n".join(simple_text_lines),
        "username": "Rivo",
        "icon_emoji": ":hourglass:"
    }
    try:
        log(f"POSTing to Slack webhook: {webhook_url[:50]}...")
        r = requests.post(webhook_url, json=payload, timeout=10)
        log(f"Slack API response status: {r.status_code}")
        log(f"Slack API response text: {r.text}")
        if r.status_code == 200:
            log(f"Sent Slack notification successfully")
        else:
            raise requests.exceptions.HTTPError(f"Slack returned {r.status_code}: {r.text}")
    except Exception as e:
        log(f"Failed to send Slack notification: {type(e).__name__}: {e}")

def write_outputs(df: pd.DataFrame, summary: dict, first: datetime.date, today: datetime.date):
    DATA.mkdir(parents=True, exist_ok=True)
    EXPORTS.mkdir(parents=True, exist_ok=True)
    csv_path = DATA / f"time_{iso(first)}_{iso(today)}.csv"
    df.to_csv(csv_path, index=False, quoting=csv.QUOTE_MINIMAL)
    stamp = today.strftime("%Y-%m-%d")
    summary_path = EXPORTS / f"summary_{stamp}.txt"
    lines = [
        f"Rivo • Curaleaf Retainer • {stamp}",
        f"Month window: {iso(first)} → {iso(today)}",
        f"Actual hours: {summary['actual_hours']}",
        f"Monthly budget: {summary['monthly_budget']}",
        f"Elapsed: {summary['elapsed_days']}/{summary['days_in_month']} days",
        f"Pace target (to date): {summary['pace_target_hours']} hrs",
        f"Variance: {summary['variance_hours']} hrs ({summary['pct_of_pace']}% of pace)",
        f"Budget used: {summary['pct_used_of_budget']}%",
    ]
    summary_path.write_text("\n".join(lines) + "\n")
    log(f"Wrote raw CSV: {csv_path}")
    log(f"Wrote summary: {summary_path}")
    print("\n".join(lines))
    try:
        slack_webhook = get_slack_webhook()
        log(f"get_slack_webhook() returned: {type(slack_webhook)}, value: {slack_webhook[:50] if slack_webhook else None}...")
        if slack_webhook:
            log(f"Slack webhook URL found, sending notification...")
            send_slack_notification(slack_webhook, summary, first, today, csv_path, summary_path)
        else:
            log(f"No SLACK_WEBHOOK_URL set in .env, skipping Slack notification")
    except Exception as e:
        log(f"Error checking for Slack webhook: {e}")

def main():
    try:
        cfg = load_config()
        api_key = load_env()
        project_name = cfg["project_name"]
        monthly_budget = float(cfg["monthly_budget_hours"])
        log(f"Starting Rivo for project: {project_name}")
        pid = get_project_id(api_key, project_name)
        log(f"Project ID: {pid}")
        rows, first, today = fetch_time_this_month(api_key, pid)
        total_hours, df = aggregate_hours(rows)
        log(f"Fetched {len(rows)} rows. Total hours: {round(total_hours,2)}")
        summary = pacing_summary(total_hours, monthly_budget, today)
        write_outputs(df, summary, first, today)
        log("Rivo run completed.")
    except Exception as e:
        log(f"ERROR: {e}")
        raise

if __name__ == "__main__":
    main()
