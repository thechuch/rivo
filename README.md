# Rivo - Curaleaf Everhour Tracking

Automated month-to-date Everhour time tracking with Slack notifications.

## Setup

### Local Development

1. Create `.env` file in `curaleaf/`:
   ```
   EVERHOUR_API_KEY=your_api_key
   SLACK_WEBHOOK_URL=your_webhook_url
   ```

2. Install dependencies:
   ```bash
   python3 -m venv .venv
   source .venv/bin/activate
   pip install -r requirements.txt
   ```

3. Run manually:
   ```bash
   .venv/bin/python curaleaf/scripts/rivo.py
   ```

### GitHub Actions (Cloud Scheduling)

1. Push this repo to GitHub (can be private)

2. Add secrets in GitHub:
   - Go to Settings → Secrets and variables → Actions
   - Add `EVERHOUR_API_KEY`
   - Add `SLACK_WEBHOOK_URL`

3. The workflow will run automatically on M/W/F at 9:15am PT

## Configuration

Edit `curaleaf/config.json`:
```json
{
  "project_name": "Curaleaf Retainer",
  "monthly_budget_hours": 500
}
```

## Schedule

- **Daily at 5:00am PT** (via GitHub Actions)
- Posts summary to Slack channel `#cl_tracking`
- Note: Time is UTC-based; will be 5am PST, 6am PDT during daylight saving time

