import logging
import os
from pathlib import Path
from typing import List

import discord
from discord import app_commands
from discord.ext import commands
from dotenv import load_dotenv

from sbeve.config import config

# root logger
logging.basicConfig(level=logging.INFO)

# handles logging for this code
logger = logging.getLogger(__name__)

load_dotenv()
BOT_TOKEN = os.getenv("BOT_TOKEN")

GUILD = discord.Object(id=config["guild_id"])
print(GUILD)
intents = discord.Intents.default()

intents.message_content = True

# get directory bot.py is in (to load cogs)
bot_dir = Path(__file__).parent
cogs_path = bot_dir / "cogs"

class CustomBot(commands.Bot):
    # Suppress error on the User attribute being None
    user: discord.ClientUser
    command_names: List = []

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)

    async def setup_hook(self) -> None:
        # load extensions/cogs
        cogs_dir = os.fsencode(str(cogs_path))
        for file in os.listdir(cogs_dir):
            filename = os.fsdecode(file)

            # list of known ignorable files
            ignorable = {"__pycache__", "__init__.py"}
            for cog in config["ignored_cogs"]:
                ignorable.add(cog)

            if filename in ignorable:
                pass

            # if it's not a .py cog, why is it here? ignore it and warn
            elif not filename.endswith(".py"):
                logger.warning(f"Skipping file of unexpected type: {filename}")
            else:
                # load the cog
                await self.load_extension(f"sbeve.cogs.{os.path.splitext(filename)[0]}")

        # format help text for all commands
        for command in bot.walk_commands():
            if command.help:
                command.help = command.help.format(
                    bot_name=bot.user, prefix=config["prefix"]
                )
            # build a list of top-level commands.
            self.command_names.append(command.name)

        self.tree.copy_global_to(guild=GUILD)
        await self.tree.sync(guild=GUILD)

    async def on_ready(self):
        logger.info(f"We have logged in as {self.user} (ID: {self.user.id})")
        logger.info("--------")

    async def on_command_error(self, context, exception, /):
        await super().on_command_error(context, exception)

        # tell the user nothing if the reason they can't run is no privilege
        if isinstance(exception, commands.CheckAnyFailure):
            return

        # tell the user they can't use commands in dms
        if isinstance(exception, commands.NoPrivateMessage):
            await context.channel.send("Commands cannot be used in DMs.")
            return

        await context.channel.send(
            f"Error in command {context.command.name}:\n"
            f"Is your input correct? "
            f"Check `{config['prefix']}help {context.command.name}`."
        )


class MyHelpCommand(commands.DefaultHelpCommand):
    def get_ending_note(self):
        return config["help_end"]

    def get_command_signature(self, command):
        return super().get_command_signature(command)


help_command = MyHelpCommand()

bot = CustomBot(
    command_prefix=config["prefix"],
    description=config["description"],
    intents=intents,
    help_command=help_command,
)

# help slash's command autocomplete
async def command_autocomplete(
    interaction: discord.Interaction,
    current: str,
    ) -> List[app_commands.Choice[str]]:
    return [
        app_commands.Choice(name=command, value=command)
        for command in bot.command_names if current.lower() in command.lower()
    ][:25]

# help command as slash command
@bot.tree.command(description="Show help for a command (or bot in general)")
@app_commands.describe(
    command="The command to get help for"
)
@app_commands.autocomplete(command=command_autocomplete)
async def help(interaction: discord.Interaction, command: str = None):
    """Show help for a command (or bot in general)"""
    ctx = await bot.get_context(interaction)
    await interaction.response.send_message(interaction.user.display_name +
        f" requested help{"" if command is None else f" on {command}"}:")
    if command is None:
        await ctx.send_help()
    else:
        await ctx.send_help(command)

def main():
    bot.run(BOT_TOKEN)

if __name__ == "__main__":
    main()
