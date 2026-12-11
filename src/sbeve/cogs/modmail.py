import io
import json
import logging
from pathlib import Path

import anyio
import discord
from discord.ext import commands

from sbeve.config import config

logger = logging.getLogger(__name__)

proj_root = Path(__file__).resolve().parent.parent.parent.parent
persistent_path = proj_root / "persistent.json"

with open(persistent_path, "r") as f:
    persistent_info = json.load(f)

modmail_embed_path = proj_root / "config" / "modmail_embed.json"

with open(modmail_embed_path, "r") as f:
    modmail_embed_data = json.load(f)

# A simple View for a persistent "Open Modmail" button
class PersistentModmailButton(discord.ui.View):
    def __init__(self):
        super().__init__(timeout=None)

    # Define the Open Modmail button
    # When pressed, this does the following:
    #   Creates a temporary channel
    #   Allows all staff and user who pressed button to see channel
    @discord.ui.button(
        label="Open Modmail",
        style=discord.ButtonStyle.primary,
        custom_id="persistent_modmail_button:open_modmail",
    )
    async def open_modmail(
        self, interaction: discord.Interaction, button: discord.ui.Button
    ):
        # Log button press
        logger.info(
            f"{interaction.user.name} (ID {interaction.user.id}) "
            + "pressed open modmail button."
        )

        # create a new modmail channel
        modmail_channel = await create_modmail_channel(
            interaction.guild,
            interaction.user,
            "Open Modmail button pressed",
        )

        await interaction.response.send_message(
            f"{interaction.user.name}: Modmail opened, in <#{modmail_channel.id}>",
            ephemeral=True,
        )


async def create_modmail_channel(
    guild: discord.Guild,
    user_for: discord.User,
    reason: str,
):
    """Creates a temporary modmail channel.

    This is a helper function for use with the 'open modmail button'.
    Keyword arguments:
    guild -- the guild in which to create the channel
    user_for -- the member for which to create the channel
    reason -- the reason for creating the channel
    """
    modmail_id = persistent_info["MODMAIL_NEXT_ID"]
    overwrites = {
        guild.default_role: discord.PermissionOverwrite(read_messages=False),
        guild.me: discord.PermissionOverwrite(read_messages=True),
        user_for: discord.PermissionOverwrite(read_messages=True,attach_files=True),
        guild.get_role(config["staff_member_role_id"]): discord.PermissionOverwrite(
            read_messages=True
        ),
    }

    # make sure we are in a guild
    assert guild is not None

    # create the channel
    new_channel = await guild.create_text_channel(
        name=f"modmail-ticket-{modmail_id}",
        overwrites=overwrites,
        topic=str(user_for.id),
        reason=reason,
        category=guild.get_channel(config["modmail_category_id"]),
    )
    logger.info(f"Modmail channel <#{new_channel.id}> created for <@{user_for.id}>")

    # an id was used. go to the next one
    persistent_info["MODMAIL_NEXT_ID"] += 1

    # record that the id was used in config
    async with await anyio.open_file(persistent_path, "w") as outfile:
        json_string = json.dumps(persistent_info, sort_keys=True, indent=4)
        await outfile.write(json_string)

    await new_channel.send(f"Hello <@{user_for.id}>\nWhat can we help you with?")
    return new_channel


class Modmail(commands.Cog):
    def __init__(self, bot):
        self.bot = bot

    @commands.hybrid_command()
    @commands.guild_only()
    @commands.check_any(
        commands.is_owner(),
        commands.has_role(config["admin_role_id"]),
        commands.has_guild_permissions(administrator=True),
    )
    async def send_modmail_embed(self, ctx):
        """Sends the "Open Modmail" embed."""

        # parse modmail_embed_data
        embed = discord.Embed.from_dict(modmail_embed_data)

        await ctx.send(embed=embed, view=PersistentModmailButton())

    @commands.hybrid_command()
    @commands.guild_only()
    # requires no privilege checking because everyone who can see the modmail channel
    # should have the right to close it
    async def close_modmail(self, ctx):
        """Closes the modmail channel it is called in."""
        if ctx.channel.name.startswith("modmail-ticket-"):
            await ctx.send("Closing ticket...")

            # get the user for whom the channel is
            user = await self.bot.fetch_user(ctx.channel.topic)
            # retrieve all the messages in the channel
            messages = [
                message
                async for message in ctx.channel.history(limit=None, oldest_first=True)
            ]

            # parse modmail ticket's id and generate file path
            modmail_id = int(ctx.channel.name.split("-")[2])
            log_filename = f"{ctx.channel.name}-{ctx.channel.topic}.md"

            # get the log file path
            log_filepath = proj_root / f"modmail-logs/{log_filename}"

            # log that modmail is being closed
            logger.info(f"Closing and archiving modmail #{modmail_id}...")

            # record messages before ones with attachments
            msgs_before_with_attachments = [
                ""
            ]  # init with empty str for smth to append to
            # record messages with attachments
            msgs_to_forward = []
            # record attachments info messages
            attachments_infos_all = []

            # use a set to only show user IDs the first time
            ids_shown = {
                user.id,
            }  # the user for's id is shown in header

            # read all messages into the file
            with open(log_filepath, "w") as file:
                file.write(
                    f"# Log of Modmail #{modmail_id} for {user.name} "
                    f"(ID {user.id})  \n\n"
                )

                # go through all messages
                for message in messages:
                    # create log message with info
                    logged_message = (
                        f"{message.author.name}"
                        f"{
                            ''
                            if message.author.id in ids_shown
                            else f' (id {message.author.id})'
                        }"
                        f" at {message.created_at.strftime('%d %b %H:%M')}"
                        f"{
                            ''
                            if message.edited_at is None
                            else ' (edited '
                            f'{message.edited_at.strftime("%d %b %H:%M")})'
                        }"
                        f": {message.content}  \n"
                    )

                    if len(message.stickers) > 0:  # if the message had stickers
                        logged_message += (
                            "The above message also had the following "
                            + f"sticker{'' if len(message.stickers) == 1 else 's'}:  \n"
                            + "  \n".join(
                                [f"ID: `{sticker.id}`" for sticker in message.stickers]
                            )
                            + "  \n"
                        )

                    ids_shown.add(message.author.id)
                    file.write(logged_message)

                    if len(message.attachments) > 0:  # if msg has attachments
                        # add message to list of messages with attachments
                        msgs_to_forward.append(message)

                        # move messages before attachment message to next
                        msgs_before_with_attachments.append("")

                        # put all the attachment infos into a list
                        attachments_info_str = []
                        for attachment in message.attachments:
                            # The attachment's media type type (parsed from media type)
                            if attachment.content_type is not None:
                                attachment_type = attachment.content_type.split("/")[0]
                            else:
                                attachment_type = None

                            # append the attachment's information
                            attachments_info_str.append(
                                (
                                    f"{attachment_type} "
                                    f"named {attachment.filename}, "
                                    f"id {attachment.id}"
                                )
                            )

                        # send the attachment info
                        file.write(
                            "The above message also had these attachments:  \n```"
                        )
                        file.write("  \n" + "  \n".join(attachments_info_str) + "  \n")
                        file.write(
                            "```  \nThese attachments have been resent alongside this "
                            "document in the logs channel.  \n\n"
                        )

                        # append the attachments info string
                        attachments_infos_all.append("\n".join(attachments_info_str))
                    # if the message has no attachments but is a forwarded msg
                    elif message.flags.forwarded:
                        # add message to list of messages to forward
                        msgs_to_forward.append(message)
                        # move messages before attachment message to next
                        msgs_before_with_attachments.append("")
                        # move attachments info to next
                        attachments_infos_all.append(None)

                        # inform within file
                        file.write(
                            "The above message contained a forward, and has been resent"
                            " alongside this document in the logs channel.  \n\n"
                        )

                    else:  # it's a normal message
                        msgs_before_with_attachments[-1] += logged_message

            # send the file to the logs channel
            modmail_logs_channel = self.bot.get_channel(
                config["modmail_logs_channel_id"]
            )
            with open(log_filepath, "rb") as fp:
                logs_message = await modmail_logs_channel.send(
                    f"Modmail #{modmail_id} for {user.name} closed. Logs attached.",
                    file=discord.File(fp, log_filename),
                )

            # make a thread from the message with the file
            logs_thread = await logs_message.create_thread(
                name=f"Modmail #{modmail_id} for {user.name}"
            )
            # forward all messages to be forwarded to this thread
            for idx, msg in enumerate(msgs_to_forward):
                # send all messages not forwarded as .md file
                # turn the messages into a buffer
                # header is necessary, otherwise error 418 if two attachments are sent
                # after each other
                buffer_msgs_before = io.BytesIO(
                    (
                        "Messages between attachments/forwards:  \n"
                        + msgs_before_with_attachments[idx]
                    ).encode("utf-8")
                )
                # pass it into a discord.File
                file_msgs_before = discord.File(
                    buffer_msgs_before,
                    filename="messages.md",
                )
                # send the discord file
                await logs_thread.send(file=file_msgs_before)

                # forward the attachment/forward and send its info
                await msg.forward(logs_thread)
                await logs_thread.send(
                    "The above message "
                    f"{"with attachments\n```" f"{attachments_infos_all[idx]}\n```"
                    if attachments_infos_all[idx] is not None else ""}"
                    "was sent by "
                    f"{msg.author.name} at <t:{int(msg.created_at.timestamp())}> "
                    f"({msg.created_at.strftime('%a %d %b %Y %H:%M')} UTC)."
                )

            # send the messages after the last attachment
            buffer_msgs_before = io.BytesIO(
                (
                    "Messages after last attachment:  \n"
                    + msgs_before_with_attachments[-1]
                ).encode("utf-8")
            )
            # pass it into a discord.File
            file_msgs_before = discord.File(
                buffer_msgs_before,
                filename="messages.md",
            )
            # send the discord file
            await logs_thread.send(file=file_msgs_before)

            logger.info(
                f"Modmail #{modmail_id} closed and archived: {logs_thread.jump_url}"
            )
            # delete the now completely archived thread
            await ctx.channel.delete(reason="Modmail completely archived.")

        else:
            await ctx.send("This isn't a modmail ticket, silly!")


async def setup(bot):
    await bot.add_cog(Modmail(bot))
    bot.add_view(PersistentModmailButton())
