import os
import json
import html
import io
import logging
from datetime import datetime, timezone
from pathlib import Path

import discord
from discord import app_commands
from discord.ext import commands
from dotenv import load_dotenv

load_dotenv()

TOKEN = os.getenv("DISCORD_TOKEN")
DATA_FILE = Path("guild_config.json")
BRAND = "TABAHI TICKET BOT"
TEAL = 0x14B8A6
TICKET_BANNER_URL = os.getenv("TICKET_BANNER_URL", "").strip()

logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s | %(levelname)s | %(name)s | %(message)s",
)
log = logging.getLogger("tabahi-ticket-bot")


def load_config() -> dict:
    if not DATA_FILE.exists():
        return {}
    try:
        return json.loads(DATA_FILE.read_text(encoding="utf-8"))
    except (json.JSONDecodeError, OSError):
        log.exception("Could not read guild_config.json")
        return {}


CONFIG = load_config()


def save_config() -> None:
    DATA_FILE.write_text(json.dumps(CONFIG, indent=2), encoding="utf-8")


def guild_config(guild_id: int) -> dict:
    return CONFIG.get(str(guild_id), {})


def update_ticket_topic(owner_id: int, claimed_by: int = 0) -> str:
    return f"ticket_owner={owner_id};claimed_by={claimed_by}"


def parse_ticket_topic(topic: str | None) -> tuple[int | None, int]:
    values = {}
    for item in (topic or "").split(";"):
        if "=" in item:
            key, value = item.split("=", 1)
            values[key.strip()] = value.strip()
    try:
        owner_id = int(values["ticket_owner"])
    except (KeyError, ValueError):
        owner_id = None
    try:
        claimed_by = int(values.get("claimed_by", "0"))
    except ValueError:
        claimed_by = 0
    return owner_id, claimed_by


def is_ticket_channel(channel: discord.abc.GuildChannel) -> bool:
    owner_id, _ = parse_ticket_topic(getattr(channel, "topic", None))
    return owner_id is not None


def staff_member(member: discord.Member, cfg: dict) -> bool:
    role_id = cfg.get("staff_role_id")
    return member.guild_permissions.administrator or (
        role_id is not None and any(role.id == int(role_id) for role in member.roles)
    )


def base_embed(title: str, description: str) -> discord.Embed:
    embed = discord.Embed(title=title, description=description, color=TEAL)
    embed.set_footer(text=BRAND)
    return embed


class TicketIntakeModal(discord.ui.Modal):
    def __init__(self, category_key: str, category_label: str):
        super().__init__(title=f"{category_label} Ticket Form", timeout=300)
        self.category_key = category_key
        self.category_label = category_label
        self.subject = discord.ui.TextInput(
            label="Subject",
            placeholder="Briefly describe what you need help with",
            max_length=100,
        )
        self.details = discord.ui.TextInput(
            label="Explain your issue",
            placeholder="Give us the details so our staff can help you",
            style=discord.TextStyle.paragraph,
            min_length=10,
            max_length=1000,
        )
        self.proof = discord.ui.TextInput(
            label="Proof / Order ID (optional)",
            placeholder="Paste a screenshot link, transaction ID, or leave blank",
            required=False,
            max_length=300,
        )
        self.add_item(self.subject)
        self.add_item(self.details)
        self.add_item(self.proof)

    async def on_submit(self, interaction: discord.Interaction):
        if interaction.guild is None or not isinstance(interaction.user, discord.Member):
            return await interaction.response.send_message(
                "Tickets can only be opened inside a server.", ephemeral=True
            )

        cfg = guild_config(interaction.guild.id)
        category = interaction.guild.get_channel(int(cfg.get("category_id", 0)))
        staff_role = interaction.guild.get_role(int(cfg.get("staff_role_id", 0)))
        if not isinstance(category, discord.CategoryChannel) or staff_role is None:
            return await interaction.response.send_message(
                "Ticket setup is incomplete. Ask an administrator to run /setup again.",
                ephemeral=True,
            )

        for channel in category.text_channels:
            owner_id, _ = parse_ticket_topic(channel.topic)
            if owner_id == interaction.user.id:
                return await interaction.response.send_message(
                    f"You already have an open ticket: {channel.mention}", ephemeral=True
                )

        await interaction.response.defer(ephemeral=True, thinking=True)
        safe_name = "".join(
            character.lower() if character.isalnum() else "-"
            for character in interaction.user.name
        ).strip("-")[:18] or "member"
        channel_name = f"ticket-{safe_name}"
        if any(ch.name == channel_name for ch in category.text_channels):
            channel_name = f"{channel_name}-{str(interaction.user.id)[-4:]}"

        overwrites = {
            interaction.guild.default_role: discord.PermissionOverwrite(view_channel=False),
            interaction.user: discord.PermissionOverwrite(
                view_channel=True, send_messages=True, read_message_history=True,
                attach_files=True, embed_links=True
            ),
            staff_role: discord.PermissionOverwrite(
                view_channel=True, send_messages=True, read_message_history=True,
                manage_messages=True, attach_files=True, embed_links=True
            ),
        }
        if interaction.guild.me:
            overwrites[interaction.guild.me] = discord.PermissionOverwrite(
                view_channel=True, send_messages=True, read_message_history=True,
                manage_channels=True, attach_files=True, embed_links=True
            )

        try:
            channel = await interaction.guild.create_text_channel(
                channel_name, category=category, overwrites=overwrites,
                topic=update_ticket_topic(interaction.user.id),
                reason=f"Ticket opened by {interaction.user}",
            )
            embed = base_embed(
                f"📩 {self.category_label}",
                f"Hello {interaction.user.mention}! Our support team will help you soon.",
            )
            embed.add_field(name="Subject", value=str(self.subject), inline=False)
            embed.add_field(name="Issue Details", value=str(self.details), inline=False)
            if str(self.proof).strip():
                embed.add_field(name="Proof / Order ID", value=str(self.proof), inline=False)
            embed.add_field(name="Opened by", value=interaction.user.mention, inline=True)
            embed.add_field(name="Category", value=self.category_label, inline=True)
            await channel.send(
                content=f"{interaction.user.mention} • {staff_role.mention}",
                embed=embed, view=TicketControls(),
                allowed_mentions=discord.AllowedMentions(users=True, roles=True),
            )
            await interaction.followup.send(
                f"Your ticket has been created: {channel.mention}", ephemeral=True
            )
        except discord.Forbidden:
            await interaction.followup.send(
                "I cannot create the ticket. Check the bot role and channel permissions.",
                ephemeral=True,
            )
        except discord.HTTPException:
            log.exception("Ticket creation failed")
            await interaction.followup.send(
                "Ticket creation failed. Please try again later.", ephemeral=True
            )


class TicketCategorySelect(discord.ui.Select):
    def __init__(self):
        options = [
            discord.SelectOption(label="Place Order", value="order", emoji="🛒",
                                 description="Place an order for ranks, keys or shards"),
            discord.SelectOption(label="General Support", value="general", emoji="📋",
                                 description="General support and questions"),
            discord.SelectOption(label="Bug Report", value="bug", emoji="🐛",
                                 description="Report a bug or issue"),
            discord.SelectOption(label="Partnership", value="partnership", emoji="🤝",
                                 description="Partnership and collaboration inquiries"),
            discord.SelectOption(label="Claim Rewards", value="rewards", emoji="🎁",
                                 description="Get help claiming your rewards"),
        ]
        super().__init__(
            placeholder="📩 How Can We Help You?",
            min_values=1,
            max_values=1,
            options=options,
            custom_id="tabahi:ticket_category",
        )

    async def callback(self, interaction: discord.Interaction):
        if interaction.guild is None:
            return await interaction.response.send_message(
                "Tickets can only be opened inside a server.", ephemeral=True
            )
        cfg = guild_config(interaction.guild.id)
        category = interaction.guild.get_channel(int(cfg.get("category_id", 0)))
        staff_role = interaction.guild.get_role(int(cfg.get("staff_role_id", 0)))
        if not isinstance(category, discord.CategoryChannel) or staff_role is None:
            return await interaction.response.send_message(
                "An administrator must run /setup before tickets can be opened.",
                ephemeral=True,
            )
        for channel in category.text_channels:
            owner_id, _ = parse_ticket_topic(channel.topic)
            if owner_id == interaction.user.id:
                return await interaction.response.send_message(
                    f"You already have an open ticket: {channel.mention}", ephemeral=True
                )

        labels = {
            "order": "Place Order",
            "general": "General Support",
            "bug": "Bug Report",
            "partnership": "Partnership",
            "rewards": "Claim Rewards",
        }
        key = self.values[0]
        await interaction.response.send_modal(TicketIntakeModal(key, labels[key]))


class TicketPanel(discord.ui.View):
    def __init__(self):
        super().__init__(timeout=None)
        self.add_item(TicketCategorySelect())


class TicketControls(discord.ui.View):
    def __init__(self):
        super().__init__(timeout=None)

    @discord.ui.button(
        label="Claim Ticket", style=discord.ButtonStyle.primary,
        emoji="🙋", custom_id="tabahi:claim"
    )
    async def claim(self, interaction: discord.Interaction, button: discord.ui.Button):
        if not interaction.guild or not isinstance(interaction.user, discord.Member):
            return await interaction.response.send_message("Server only.", ephemeral=True)
        cfg = guild_config(interaction.guild.id)
        if not staff_member(interaction.user, cfg):
            return await interaction.response.send_message(
                "Only support staff can claim tickets.", ephemeral=True
            )
        if not isinstance(interaction.channel, discord.TextChannel) or not is_ticket_channel(interaction.channel):
            return await interaction.response.send_message(
                "This button only works inside a ticket.", ephemeral=True
            )
        owner_id, claimed_by = parse_ticket_topic(interaction.channel.topic)
        if claimed_by:
            claimed_user = interaction.guild.get_member(claimed_by)
            claimed_text = claimed_user.mention if claimed_user else f"`{claimed_by}`"
            return await interaction.response.send_message(
                f"This ticket is already claimed by {claimed_text}.", ephemeral=True
            )
        await interaction.channel.edit(
            topic=update_ticket_topic(owner_id, interaction.user.id),
            reason=f"Ticket claimed by {interaction.user}",
        )
        await interaction.response.send_message(
            f"🙋 Ticket claimed by {interaction.user.mention}.", 
            allowed_mentions=discord.AllowedMentions(users=True)
        )

    @discord.ui.button(
        label="Close Ticket", style=discord.ButtonStyle.danger,
        emoji="🔒", custom_id="tabahi:close"
    )
    async def close(self, interaction: discord.Interaction, button: discord.ui.Button):
        if not interaction.guild or not isinstance(interaction.user, discord.Member):
            return await interaction.response.send_message("Server only.", ephemeral=True)
        if not isinstance(interaction.channel, discord.TextChannel) or not is_ticket_channel(interaction.channel):
            return await interaction.response.send_message(
                "This button only works inside a ticket.", ephemeral=True
            )
        cfg = guild_config(interaction.guild.id)
        owner_id, _ = parse_ticket_topic(interaction.channel.topic)
        is_owner = interaction.user.id == owner_id
        if not is_owner and not staff_member(interaction.user, cfg):
            return await interaction.response.send_message(
                "Only the ticket creator or support staff can close this ticket.",
                ephemeral=True,
            )
        await interaction.response.defer(ephemeral=True, thinking=True)
        await close_ticket(interaction.channel, cfg, interaction.user)
        await interaction.followup.send("Ticket closed and transcript processed.", ephemeral=True)


async def close_ticket(
    channel: discord.TextChannel, cfg: dict, closed_by: discord.Member
) -> None:
    """Create an HTML transcript, send it to the log channel, then delete the ticket."""
    owner_id, claimed_by = parse_ticket_topic(channel.topic)
    rows = []
    async for message in channel.history(limit=None, oldest_first=True):
        timestamp = message.created_at.strftime("%Y-%m-%d %H:%M:%S UTC")
        author = html.escape(f"{message.author} ({message.author.id})")
        content = html.escape(message.clean_content).replace("\n", "<br>")
        attachment_text = ""
        if message.attachments:
            links = [
                f'<a href="{html.escape(a.url, quote=True)}">{html.escape(a.filename)}</a>'
                for a in message.attachments
            ]
            attachment_text = "<br>Attachments: " + ", ".join(links)
        rows.append(
            f"<article><small>{html.escape(timestamp)}</small>"
            f"<b>{author}</b><p>{content}</p>{attachment_text}</article>"
        )

    page = f"""<!doctype html>
<html><head><meta charset="utf-8"><title>{html.escape(channel.name)} transcript</title>
<style>
body{{font-family:Arial,sans-serif;background:#111827;color:#e5e7eb;padding:24px}}
h1{{color:#c4b5fd}} article{{background:#1f2937;border-radius:8px;padding:12px;margin:10px 0}}
small{{color:#9ca3af;margin-right:12px}} p{{white-space:normal;overflow-wrap:anywhere}}
</style></head><body><h1>{BRAND} — {html.escape(channel.name)}</h1>
<p>Closed by {html.escape(str(closed_by))} at {datetime.now(timezone.utc).isoformat()}</p>
{''.join(rows)}
</body></html>"""
    transcript = discord.File(
        io.BytesIO(page.encode("utf-8")),
        filename=f"{channel.name}-transcript.html",
    )

    log_channel = channel.guild.get_channel(int(cfg.get("log_channel_id", 0)))
    if isinstance(log_channel, discord.TextChannel):
        embed = base_embed("🔒 Ticket Closed", f"**Channel:** #{channel.name}\n**Closed by:** {closed_by.mention}")
        if owner_id:
            embed.add_field(name="Ticket owner ID", value=str(owner_id), inline=True)
        if claimed_by:
            embed.add_field(name="Claimed by ID", value=str(claimed_by), inline=True)
        try:
            await log_channel.send(embed=embed, file=transcript)
        except discord.HTTPException:
            log.exception("Could not send transcript to log channel")
    else:
        log.warning("No valid log channel configured; transcript will not be delivered.")

    try:
        await channel.delete(reason=f"Ticket closed by {closed_by}")
    except discord.HTTPException:
        log.exception("Could not delete closed ticket channel")


intents = discord.Intents.default()
intents.members = True
intents.message_content = True

bot = commands.Bot(command_prefix="!", intents=intents)


@bot.event
async def on_ready():
    # Persistent views keep the ticket panel and ticket buttons working after restarts.
    bot.add_view(TicketPanel())
    bot.add_view(TicketControls())
    try:
        synced = await bot.tree.sync()
        log.info("Synced %s slash commands.", len(synced))
    except discord.HTTPException:
        log.exception("Slash command sync failed")
    log.info("Logged in as %s (ID: %s)", bot.user, bot.user.id if bot.user else "unknown")


@bot.event
async def on_member_join(member: discord.Member):
    cfg = guild_config(member.guild.id)
    channel = member.guild.get_channel(int(cfg.get("welcome_channel_id", 0)))
    if isinstance(channel, discord.TextChannel):
        embed = base_embed(
            "💜 Welcome!",
            f"Welcome to **{member.guild.name}**, {member.mention}!\n"
            "Please read the server rules and open a ticket if you need help.",
        )
        embed.set_thumbnail(url=member.display_avatar.url)
        try:
            await channel.send(embed=embed)
        except discord.HTTPException:
            log.exception("Could not send welcome message")


@bot.tree.command(name="setup", description="Configure ticket category, staff role, logs and welcome channel.")
@app_commands.checks.has_permissions(administrator=True)
@app_commands.describe(
    category="Discord category where ticket channels will be created",
    staff_role="Role allowed to view, claim and manage tickets",
    log_channel="Channel where closed-ticket transcripts are sent",
    welcome_channel="Optional channel for member welcome messages",
)
async def setup(
    interaction: discord.Interaction,
    category: discord.CategoryChannel,
    staff_role: discord.Role,
    log_channel: discord.TextChannel,
    welcome_channel: discord.TextChannel | None = None,
):
    if interaction.guild is None:
        return await interaction.response.send_message("Server only.", ephemeral=True)
    CONFIG[str(interaction.guild.id)] = {
        "category_id": category.id,
        "staff_role_id": staff_role.id,
        "log_channel_id": log_channel.id,
        "welcome_channel_id": welcome_channel.id if welcome_channel else 0,
    }
    save_config()
    await interaction.response.send_message(
        "✅ TABAHI TICKET BOT setup saved!\n"
        f"Ticket category: {category.mention}\n"
        f"Staff role: {staff_role.mention}\n"
        f"Transcript logs: {log_channel.mention}\n"
        + (f"Welcome channel: {welcome_channel.mention}" if welcome_channel else "Welcome messages: not configured"),
        ephemeral=True,
    )


@bot.tree.command(name="panel", description="Post the ticket creation panel in this channel.")
@app_commands.checks.has_permissions(administrator=True)
async def panel(interaction: discord.Interaction):
    if interaction.guild is None or not isinstance(interaction.channel, discord.TextChannel):
        return await interaction.response.send_message("Use this command in a server text channel.", ephemeral=True)
    cfg = guild_config(interaction.guild.id)
    if not cfg.get("category_id") or not cfg.get("staff_role_id"):
        return await interaction.response.send_message("Run `/setup` first.", ephemeral=True)
    embed = discord.Embed(
        title="🎫 Support Ticket System",
        description=(
            "Select a category from the menu below to open a ticket.\n\n"
            "🛒 **Place Order** — `ᴘʟᴀᴄᴇ ᴀɴ ᴏʀᴅᴇʀ`\n"
            "📋 **General Support** — `ɢᴇɴᴇʀᴀʟ ꜱᴜᴘᴘᴏʀᴛ & Qᴜᴇꜱᴛɪᴏɴꜱ`\n"
            "🐛 **Bug Report** — `ʀᴇᴘᴏʀᴛ ᴀ ʙᴜɢ ᴏʀ ɪꜱꜱᴜᴇ`\n"
            "🤝 **Partnership** — `ᴘᴀʀᴛɴᴇʀꜱʜɪᴘ & ᴄᴏʟʟᴀʙᴏʀᴀᴛɪᴏɴ ɪɴqᴜɪʀɪᴇꜱ`\n"
            "🎁 **Claim Rewards** — `ɢᴇᴛ ʜᴇʟᴘ ᴄʟᴀɪᴍɪɴɢ ʏᴏᴜʀ ʀᴇᴡᴀʀᴅꜱ`\n\n"
            "⚠️ **Note:** Making tickets for fun may result in a warning.\n"
            "Our team usually responds within a few hours."
        ),
        color=TEAL,
    )
    embed.set_footer(text="TABAHI MC • SUPPORT CENTER")
    if TICKET_BANNER_URL:
        embed.set_image(url=TICKET_BANNER_URL)
    await interaction.channel.send(embed=embed, view=TicketPanel())
    await interaction.response.send_message("Ticket panel posted.", ephemeral=True)


@bot.tree.command(name="add", description="Add a member to the current ticket.")
@app_commands.checks.has_permissions(manage_channels=True)
async def add_member(interaction: discord.Interaction, member: discord.Member):
    channel = interaction.channel
    if not isinstance(channel, discord.TextChannel) or not is_ticket_channel(channel):
        return await interaction.response.send_message("Use this command inside a ticket.", ephemeral=True)
    await channel.set_permissions(
        member,
        view_channel=True, send_messages=True, read_message_history=True,
        attach_files=True, embed_links=True,
        reason=f"Added to ticket by {interaction.user}",
    )
    await interaction.response.send_message(f"Added {member.mention} to this ticket.")


@bot.tree.command(name="remove", description="Remove a member from the current ticket.")
@app_commands.checks.has_permissions(manage_channels=True)
async def remove_member(interaction: discord.Interaction, member: discord.Member):
    channel = interaction.channel
    if not isinstance(channel, discord.TextChannel) or not is_ticket_channel(channel):
        return await interaction.response.send_message("Use this command inside a ticket.", ephemeral=True)
    owner_id, _ = parse_ticket_topic(channel.topic)
    if member.id == owner_id:
        return await interaction.response.send_message(
            "The ticket creator cannot be removed. Close the ticket instead.", ephemeral=True
        )
    await channel.set_permissions(member, overwrite=None, reason=f"Removed from ticket by {interaction.user}")
    await interaction.response.send_message(f"Removed {member.mention} from this ticket.")


@bot.tree.command(name="close", description="Close the current ticket and save its transcript.")
async def close_command(interaction: discord.Interaction):
    channel = interaction.channel
    if not interaction.guild or not isinstance(interaction.user, discord.Member):
        return await interaction.response.send_message("Server only.", ephemeral=True)
    if not isinstance(channel, discord.TextChannel) or not is_ticket_channel(channel):
        return await interaction.response.send_message("Use this command inside a ticket.", ephemeral=True)
    cfg = guild_config(interaction.guild.id)
    owner_id, _ = parse_ticket_topic(channel.topic)
    if interaction.user.id != owner_id and not staff_member(interaction.user, cfg):
        return await interaction.response.send_message(
            "Only the ticket creator or support staff can close this ticket.", ephemeral=True
        )
    await interaction.response.defer(ephemeral=True, thinking=True)
    await close_ticket(channel, cfg, interaction.user)
    await interaction.followup.send("Ticket closed and transcript processed.", ephemeral=True)


@bot.tree.command(name="ticketinfo", description="Show information about the current ticket.")
async def ticket_info(interaction: discord.Interaction):
    channel = interaction.channel
    if not isinstance(channel, discord.TextChannel) or not is_ticket_channel(channel):
        return await interaction.response.send_message("This is not a ticket channel.", ephemeral=True)
    owner_id, claimed_by = parse_ticket_topic(channel.topic)
    embed = base_embed("🎫 Ticket Information", f"**Channel:** {channel.mention}\n**Owner ID:** `{owner_id}`")
    embed.add_field(name="Claimed by", value=f"`{claimed_by}`" if claimed_by else "Not claimed", inline=False)
    await interaction.response.send_message(embed=embed, ephemeral=True)


@setup.error
@panel.error
@add_member.error
@remove_member.error
async def admin_command_error(interaction: discord.Interaction, error: app_commands.AppCommandError):
    if isinstance(error, app_commands.MissingPermissions):
        message = "You need the required staff permissions to use this command."
    else:
        log.exception("Slash command error", exc_info=error)
        message = "Something went wrong. Check the bot logs or permissions."
    if interaction.response.is_done():
        await interaction.followup.send(message, ephemeral=True)
    else:
        await interaction.response.send_message(message, ephemeral=True)


if __name__ == "__main__":
    if not TOKEN:
        raise SystemExit(
            "DISCORD_TOKEN is missing. Copy .env.example to .env and add your bot token there."
        )
    bot.run(TOKEN)
