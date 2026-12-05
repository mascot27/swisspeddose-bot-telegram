# swisspeddose-bot-telegram

Automatically notifies a Telegram chat when a new SwissPedDose release is published.

## Overview

This project checks the [SwissPedDose database](https://db.swisspeddose.ch) for new releases and sends a Telegram notification if a new release is detected. It is intended for automated monitoring and alerting of updates to the SwissPedDose platform.

## How it works

1. **Fetch Release Date:**
   - The script scrapes the SwissPedDose website to extract the latest release date from the footer.
2. **Compare Dates:**
   - It compares the fetched release date with the last known release date stored in `last_release_date.txt`.
3. **Send Notification:**
   - If a new release is detected, a message is sent to Telegram and by email.
4. **No Update:**
   - If there is no new release, no notification is sent (unless you uncomment the relevant lines in the code).
5. **Weekly Notification:**
   - Every Monday a notification is sent even if no new release is detected.

## Setup

1. **Clone the repository**
2. **Install dependencies:**
   - Python 3.x
   - `requests`, `lxml`, `bs4`
   - Install with:
     ```bash
     pip install requests lxml beautifulsoup4
     ```
3. **Set environment variables:**
   - `TELEGRAM_BOT_TOKEN`: Your Telegram bot token
   - `TELEGRAM_CHAT_ID`: The chat ID to send notifications to
   - `EMAIL_FROM`: Sender email address (e.g., example@domain.com)
   - `EMAIL_USER`: SMTP username (same as `EMAIL_FROM`)
   - `EMAIL_TO`: Recipient email address for notifications
   - `EMAIL_PASS`: Gmail App Password for SMTP authentication
   - `ALWAYS_NOTIFY`: Set to `true` to always send notifications, even if no new release (default: `false`)
   - Example (on macOS/Linux):
     ```bash
     export TELEGRAM_BOT_TOKEN=your_token_here
     export TELEGRAM_CHAT_ID=your_chat_id_here
    export EMAIL_FROM=your_email@domain.com
    export EMAIL_USER=your_email@domain.com
    export EMAIL_TO=recipient@domain.com
    export EMAIL_PASS=your_app_password
    export ALWAYS_NOTIFY=false
     ```
4. **Run the script:**
   ```bash
   python check_release.py
   ```

## Dry-run mode

Test the full check without sending any notifications or writing state files:

- Set the environment variable `DRY_RUN=true` (case-insensitive), or
- Pass the `--dry-run` flag:
  ```bash
  python check_release.py --dry-run
  ```

In dry-run mode the script still fetches and parses the release date, but instead of contacting Telegram/SMTP servers it prints what it would do, e.g.:

```
[DRY RUN] Would send Telegram: New SwissPedose release published on 2026-05-12!
[DRY RUN] Would send email 'New SwissPedose Release': New SwissPedose release published on 2026-05-12!
```

It also does not write `last_release_date.txt` or `latest_check_date.txt`; the intended writes are printed instead:

```
[DRY RUN] Would write 2026-05-12 to last_release_date.txt
```

## Running tests

The test suite (`tests/test_check_release.py`) is fully offline — all HTTP access is mocked and state files are written to a temporary directory, so no credentials or network access are needed:

```bash
pip install pytest
python -m pytest
```

The same step runs automatically in GitHub Actions before the release check itself.

## File Descriptions

- `check_release.py`: Main script for checking releases and sending notifications.
- `last_release_date.txt`: Stores the date of the last detected release (auto-updated).

## Workflow

1. The script is intended to be run periodically (e.g., via cron or a scheduler).
2. On each run, it checks for a new release and sends a Telegram message if there is an update.
3. The script is idempotent and safe to run multiple times.

## Example Notification

```
New SwissPedose release published on 2025-05-21!
```
 
 ## GitHub Actions Configuration

 To automate this script in GitHub Actions, configure the following:

 ### Secrets
 - `TELEGRAM_BOT_TOKEN`: Your Telegram bot token
 - `TELEGRAM_CHAT_ID`: The chat ID for Telegram notifications
 - `EMAIL_FROM`: Sender email address (e.g. your_email@domain.com)
 - `EMAIL_USER`: SMTP username (same as `EMAIL_FROM`)
- `EMAIL_TO`: Recipient email address for notifications (e.g. jyour_email@domain.com)
- `EMAIL_PASS`: Gmail App Password for SMTP authentication


 ### Workflow Dispatch Input
 - `always_notify` (optional): Set to `'true'` to send notifications even when no new release is detected. Default is `'false'`.

 In your workflow file (`.github/workflows/check_release.yml`), the `run` step passes these as environment variables to the script.

 ## Local Environment Variables
 If running locally instead of via Actions, you can set:
 ```bash
 export TELEGRAM_BOT_TOKEN=...
 export TELEGRAM_CHAT_ID=...
 export EMAIL_FROM=...
 export EMAIL_USER=...
export EMAIL_TO=...
export EMAIL_PASS=...
export ALWAYS_NOTIFY=false  # Optional
```
