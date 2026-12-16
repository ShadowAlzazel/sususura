"""Slash commands and buttons. Every one works in her DMs as well as in servers."""
from __future__ import annotations

import logging
from typing import Literal

import discord
from discord import app_commands

from . import render
from .games import RPS, Game, rps_round
from .voice import note as voice_note
from .voice.call import CallError

logger = logging.getLogger("kitten.commands")


# ----------------------------------------------------------------- calling

async def start_call(bot, user: discord.abc.User) -> str:
    """-> what she says back. Shared by /call and the 📞 button."""
    if not bot.cfg.allows(user.id):
        return "hehe i only call friends :3"
    if not bot.voices.backends:
        return "i don't have a voice set up yet... my owner needs to give me one first 🥺"
    member = await bot.home_member(user.id)
    if member is None:
        return "you gotta be in my home server for me to call you! (discord rules, not mine nya)"
    try:
        room = await bot.phone.ring(member)
    except CallError as err:
        if str(err) == "busy":
            return "i'm on another call rn, gimme a bit and try again? 🥺"
        logger.error("call failed: %s", err)
        return "my phone broke... (voice isn't set up right, check my logs)"
    except discord.Forbidden:
        return "i need Manage Channels + Connect + Speak in my home server to call you 😿"
    return f"ringing!! 📞 hop in → {room.jump_url}"


class CallMeView(discord.ui.View):
    def __init__(self, bot):
        super().__init__(timeout=3600)
        self.bot = bot

    @discord.ui.button(label="call me", emoji="📞", style=discord.ButtonStyle.success)
    async def call(self, interaction: discord.Interaction, _button):
        await interaction.response.defer(thinking=True)
        await interaction.followup.send(await start_call(self.bot, interaction.user))


# -------------------------------------------------------------------- games

class RPSView(discord.ui.View):
    def __init__(self, bot, place: int):
        super().__init__(timeout=900)
        self.bot, self.place = bot, place
        for throw, emoji in zip(RPS, ("🪨", "📄", "✂️")):
            b = discord.ui.Button(label=throw, emoji=emoji, style=discord.ButtonStyle.primary)
            b.callback = self._make(throw)
            self.add_item(b)

    def _make(self, throw: str):
        async def press(interaction: discord.Interaction):
            game = self.bot.heart.games.get(self.place)
            if game is None or game.kind != "rps":
                game = self.bot.heart.games.start(self.place, Game("rps"))
            mine, result = rps_round(game, throw)
            self.bot.heart.mood.after_rps(result)
            await interaction.response.defer()
            person = self.bot.heart.meet(interaction.user.id, interaction.user.display_name)
            reply = await self.bot.heart.say_once(
                person, self.place, render.rps_throw(throw, mine, result), react=False)
            await interaction.followup.send(f"*{mine}!*\n{reply}", view=RPSView(self.bot, self.place))
        return press


class ForgetView(discord.ui.View):
    def __init__(self, bot, user_id: int):
        super().__init__(timeout=120)
        self.bot, self.user_id = bot, user_id

    @discord.ui.button(label="yes, forget me", style=discord.ButtonStyle.danger)
    async def yes(self, interaction: discord.Interaction, _b):
        if interaction.user.id != self.user_id:
            return await interaction.response.send_message("not your button :3", ephemeral=True)
        self.bot.heart.memory.forget(self.user_id)
        await interaction.response.edit_message(content="done. it's like we never met... hi, i'm new here 👋", view=None)


# ----------------------------------------------------------------- the tree

def build_tree(bot) -> app_commands.CommandTree:
    tree = app_commands.CommandTree(
        bot, allowed_contexts=app_commands.AppCommandContext(guild=True, dm_channel=True, private_channel=True))
    heart = bot.heart

    def me(i: discord.Interaction):
        return heart.meet(i.user.id, i.user.display_name)

    async def gate(i: discord.Interaction) -> bool:
        if bot.cfg.allows(i.user.id):
            return True
        await i.response.send_message("i only play with friends my owner added :3", ephemeral=True)
        return False

    @tree.command(description="She calls you (opens a private voice room and joins it)")
    async def call(i: discord.Interaction):
        await i.response.defer(thinking=True)
        await i.followup.send(await start_call(bot, i.user))

    @tree.command(description="End the call")
    async def hangup(i: discord.Interaction):
        if bot.phone.call and bot.phone.call.user_id in (i.user.id, bot.cfg.owner_id):
            await bot.phone.hang_up("hung up")
            return await i.response.send_message("byeee 💗 that was fun")
        await i.response.send_message("we're not on a call silly", ephemeral=True)

    @tree.command(description="Play something together")
    @app_commands.describe(game="What to play", title="For pretend: the game you're 'playing' together")
    async def play(i: discord.Interaction,
                   game: Literal["pretend", "20 questions", "would you rather", "rock paper scissors", "stop"],
                   title: str = ""):
        if not await gate(i):
            return
        place = i.channel_id
        if game == "stop":
            heart.games.stop(place)
            return await i.response.send_message("gg ✨")
        await i.response.defer(thinking=True)
        person = me(i)
        if game == "rock paper scissors":
            heart.games.start(place, Game("rps"))
            return await i.followup.send("best of... forever. throw!", view=RPSView(bot, place))
        if game == "20 questions":
            secret = (await heart.brain.complete(render.TWENTY_SECRET, temperature=1.0, max_tokens=12)).strip(" .\n")
            heart.games.start(place, Game("twenty", secret=secret or "a cat", asked=-1))
            opener = render.play_opener("twenty")
        elif game == "would you rather":
            heart.games.start(place, Game("wyr"))
            opener = render.play_opener("wyr")
        else:
            what = title or bot.activity_of(i.user.id) or "a cozy co-op game"
            heart.games.start(place, Game("pretend", title=what))
            opener = render.play_opener("pretend", what)
        reply = await heart.say_once(person, place, opener, react=False,
                                     server=not isinstance(i.channel, discord.DMChannel))
        await i.followup.send(reply or "ready!")

    @tree.command(description="Pick the voice she uses with you on calls")
    @app_commands.describe(backend="Which voice engine", voice_id="Engine-specific voice (blank = her default)")
    async def voice(i: discord.Interaction, backend: Literal["kokoro", "sovits", "amika", "elevenlabs"],
                    voice_id: str = ""):
        if not await gate(i):
            return
        if backend not in bot.voices.backends:
            have = ", ".join(bot.voices.backends) or "none"
            return await i.response.send_message(f"that voice isn't installed (have: {have})", ephemeral=True)
        me(i)
        heart.memory.set(i.user.id, voice=backend, voice_id=voice_id or None)
        if bot.phone.call and bot.phone.call.user_id == i.user.id:
            bot.phone.call.mouth.use(*bot.voices.pick(backend, voice_id))
        await i.response.send_message(f"okayy, {backend} voice it is 🎀", ephemeral=True)

    @voice.autocomplete("voice_id")
    async def voice_ids(i: discord.Interaction, current: str):
        backend = getattr(i.namespace, "backend", None)
        return [app_commands.Choice(name=v, value=v) for v in bot.voices.suggest(backend, current)]

    @tree.command(description="Let her DM you first sometimes, and when not to")
    @app_commands.describe(nudges="She can DM you first", calls="She can offer to call you",
                           voice_notes="In DMs, she sometimes (or always) answers with a voice message",
                           quiet_from="Local hour she goes quiet (0-23)", quiet_to="Local hour she may talk again",
                           utc_offset="Your hours from UTC, e.g. -8")
    async def settings(i: discord.Interaction, nudges: bool | None = None, calls: bool | None = None,
                       voice_notes: Literal["off", "sometimes", "always"] | None = None,
                       quiet_from: app_commands.Range[int, 0, 23] | None = None,
                       quiet_to: app_commands.Range[int, 0, 23] | None = None,
                       utc_offset: app_commands.Range[int, -12, 14] | None = None):
        if not await gate(i):
            return
        me(i)
        changes = {k: v for k, v in {"nudges": nudges, "calls": calls, "quiet_from": quiet_from,
                                     "quiet_to": quiet_to, "tz_offset": utc_offset}.items() if v is not None}
        if voice_notes is not None:
            changes["voice_notes"] = voice_note.SETTING[voice_notes]
        if changes:
            heart.memory.set(i.user.id, **{k: int(v) for k, v in changes.items()})
        p = heart.memory.person(i.user.id)
        await i.response.send_message(
            f"DM you first: **{'yes' if p.nudges else 'no'}** · offer calls: **{'yes' if p.calls else 'no'}**"
            f" · voice notes: **{('off', 'sometimes', 'always')[p.voice_notes]}**\n"
            f"quiet {p.quiet_from}:00–{p.quiet_to}:00 (UTC{p.tz_offset:+d}) · voice: {p.voice or bot.voices.default or 'none'}",
            ephemeral=True)

    @tree.command(description="What she remembers about you")
    async def notes(i: discord.Interaction):
        if not await gate(i):
            return
        got = heart.memory.notes(i.user.id, 40)
        body = "\n".join(f"• {n}" for n in got) or "nothing yet! tell me stuff :3"
        await i.response.send_message(body[:1900], ephemeral=True)

    @tree.command(description="Make her forget everything about you")
    async def forget(i: discord.Interaction):
        await i.response.send_message("forget everything about you? chats, notes, settings. can't undo 🥺",
                                      view=ForgetView(bot, i.user.id), ephemeral=True)

    @tree.command(description="Move to her newest dress (persona version)")
    async def dress(i: discord.Interaction, upgrade: bool = False):
        if not await gate(i):
            return
        p = me(i)
        latest = heart.wardrobe.latest
        if upgrade and p.dress != latest.version:
            heart.memory.set(i.user.id, dress=latest.version)
            return await i.response.send_message(f"new outfit! now wearing {latest.tag} ✨", ephemeral=True)
        await i.response.send_message(
            f"you know me as {heart.dress_for(p).tag}; newest is {latest.tag}", ephemeral=True)

    return tree
