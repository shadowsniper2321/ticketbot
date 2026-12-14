# TABAHI TICKET BOT

An original Python Discord ticket bot with a black-and-purple support theme.

## Features

- Slash-command setup for ticket category, staff role, transcript log channel and optional welcome channel
- Ticket panel with Place Order, General Support, Bug Report, Partnership and Claim Rewards categories
- Black-and-teal support embed with optional animated GIF banner via `TICKET_BANNER_URL`
- Private ticket channels
- One open ticket per member in the configured ticket category
- Staff claim button
- Close button and `/close` command
- HTML transcript sent to the configured log channel before ticket deletion
- `/add` and `/remove` to manage ticket members
- `/ticketinfo` for ticket details
- Optional welcome embed when a member joins
- Persistent ticket panel and ticket buttons after bot restarts

## Requirements

- Python 3.10 or newer
- A Discord application and bot
- Bot invited to your server with the permissions listed below

## 1. Create and configure the Discord bot

1. Open the Discord Developer Portal: https://discord.com/developers/applications
2. Create an application and add a Bot user.
3. Under **Bot**, enable **Server Members Intent** and **Message Content Intent**.
4. Copy the bot token. Keep it private; never paste it into chat or commit it to GitHub.
5. Invite the bot using OAuth2 URL Generator with the `bot` and `applications.commands` scopes.
6. Suggested permissions: View Channels, Send Messages, Embed Links, Attach Files, Read Message History, Manage Channels, Manage Roles (only if needed). Give the bot role enough role hierarchy to see/manage the staff role's ticket permissions.

## 2. Install and run

```bash
python3 -m venv .venv
source .venv/bin/activate
python -m pip install -r requirements.txt
cp .env.example .env
```

Edit `.env` and put your bot token after `DISCORD_TOKEN=`. Set `TICKET_BANNER_URL` to a direct animated `.gif` URL if you want the ticket banner; leave it blank to show a text-only panel.

Run:

```bash
python bot.py
```

## 3. Set up the server

In your Discord server:

1. Create a Discord **Category** for tickets.
2. Create a staff role, for example `Support Team`.
3. Create a text channel for ticket logs, for example `#ticket-logs`.
4. Run `/setup` as a server administrator. Select the ticket category, staff role, log channel, and optionally a welcome channel.
5. Run `/panel` in the channel where you want the ticket panel posted.
6. Members can select a category to open a private ticket.

## Slash commands

| Command | Who can use it | Purpose |
|---|---|---|
| `/setup` | Administrator | Save category, staff role, logs and optional welcome channel |
| `/panel` | Administrator | Post the ticket panel |
| `/add` | Members with Manage Channels | Add a member to the current ticket |
| `/remove` | Members with Manage Channels | Remove a member from the current ticket |
| `/close` | Ticket owner or configured staff | Save transcript and close ticket |
| `/ticketinfo` | Ticket channel members | Show ticket owner and claim status |

## PM2 (Linux / Codespaces)

PM2 is a process manager, not a 24/7 hosting guarantee. A Codespace can stop when it is inactive or shut down.

Install PM2 if it is not already installed:

```bash
npm install -g pm2
```

Start the bot:

```bash
pm2 start bot.py --name tabahi-ticket-bot --interpreter python3
pm2 logs tabahi-ticket-bot
pm2 status
```

After changing code:

```bash
pm2 restart tabahi-ticket-bot
```

## GitHub safety

- Do not upload `.env`.
- Do not put the bot token in `bot.py`, README, screenshots, or GitHub commits.
- If a token is accidentally exposed, reset it in the Discord Developer Portal immediately.
- `guild_config.json` is generated automatically and is excluded from Git.

## Notes

- The bot needs permission to create channels under the configured category and manage channel permission overwrites.
- The bot role must be positioned appropriately in the server role list.
- Discord application command registration can take a little time to appear.
- This project stores server configuration in `guild_config.json` on the host. Keep a private backup if you need to preserve configuration between deployments.
