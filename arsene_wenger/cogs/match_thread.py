from datetime import UTC, datetime

import discord
from discord import app_commands
from discord.ext import commands, tasks


class MatchAdminCog(commands.Cog):
    def __init__(self, bot):
        self.bot = bot
        self.match_channel_id = None
        self.check_interval_minutes = 30
        self.open_before_minutes = 75
        self.close_after_minutes = 1
        self.opened_matches = set()

    async def cog_load(self):
        self.check_matches.start()

    async def cog_unload(self):
        self.check_matches.cancel()

    def get_next_match_time(self, team_type: str):
        try:
            from cogs.fixtures import find_fixtures, parse_arsenal

            fixtures = parse_arsenal(team_type)
            fixture_list = find_fixtures(fixtures, 1)

            if not fixture_list:
                return None

            fixture = fixture_list[0]
            return fixture.date, fixture.opponent, fixture.competition
        except Exception as e:
            print(f"Error getting next match time: {e}")
            return None

    @tasks.loop(minutes=30)
    async def check_matches(self):
        if not self.match_channel_id:
            return

        try:
            for team_type, team_name in [("", "Men's"), ("women", "Women's")]:
                match_info = self.get_next_match_time(team_type)

                if not match_info:
                    continue

                match_time, opponent, competition = match_info
                current_time = datetime.now(tz=UTC)

                match_id = f"{team_type}_{match_time.strftime('%Y%m%d%H%M')}"

                time_until_match = match_time - current_time
                time_since_match = current_time - match_time

                channel = self.bot.get_channel(self.match_channel_id)
                if not channel:
                    continue

                everyone_role = channel.guild.default_role

                if (
                    0
                    <= time_until_match.total_seconds()
                    <= self.open_before_minutes * 60
                    and match_id not in self.opened_matches
                ):
                    await channel.set_permissions(
                        everyone_role,
                        view_channel=True,
                        send_messages=True,
                        reason=f"Opening channel for {team_name} match vs {opponent}",
                    )

                    await channel.send(
                        f"🔴⚪ **Arsenal {team_name} Match Thread** 🔴⚪\n"
                        f"**{opponent}** - {competition}\n"
                        f"Kickoff: {match_time.strftime('%a %b %d at %H:%M UTC')}\n"
                        f"Come on you Gunners! 🎯"
                    )

                    self.opened_matches.add(match_id)
                    print(f"Opened channel for {team_name} match: {opponent}")

                elif (
                    0
                    <= time_since_match.total_seconds()
                    <= self.close_after_minutes * 60
                    and match_id in self.opened_matches
                ):
                    # Check if there are any other upcoming matches soon
                    other_team_type = "women" if team_type == "" else ""
                    other_match_info = self.get_next_match_time(other_team_type)

                    should_close = True
                    if other_match_info:
                        other_match_time = other_match_info[0]
                        time_until_other = other_match_time - current_time
                        # Don't close if another match is starting within 60 minutes
                        if (
                            0
                            <= time_until_other.total_seconds()
                            <= self.open_before_minutes * 60
                        ):
                            should_close = False

                    if should_close:
                        await channel.set_permissions(
                            everyone_role,
                            view_channel=False,
                            send_messages=False,
                            reason=f"Closing channel after {team_name} match",
                        )

                        self.opened_matches.discard(match_id)
                        print(f"Closed channel after {team_name} match: {opponent}")

        except Exception as e:
            print(f"Error in check_matches task: {e}")

    @check_matches.before_loop
    async def before_check_matches(self):
        await self.bot.wait_until_ready()

    @app_commands.command(
        name="setup_match_channel",
        description="Sets up a channel to automatically open/close for Arsenal matches",
    )
    @app_commands.describe(channel="The channel to manage for matches")
    @app_commands.checks.has_permissions(manage_channels=True)
    async def setup_match_channel(
        self, interaction: discord.Interaction, channel: discord.TextChannel
    ):
        """
        Configure which channel should automatically open/close for matches.
        The channel will open 60 minutes before kickoff and close 10 minutes after.
        """
        self.match_channel_id = channel.id

        await interaction.response.send_message(
            f"Match channel set to {channel.mention}\n"
            f"The channel will automatically:\n"
            f"• Open {self.open_before_minutes} minutes before Arsenal matches\n"
            f"• Close {self.close_after_minutes} minutes after matches\n"
            f"• Works for both Men's and Women's teams",
            ephemeral=True,
        )

    @app_commands.command(
        name="open_channel", description="Manually open a channel for an Arsenal match"
    )
    @app_commands.describe(
        channel="The channel to open for the match",
        team="Which Arsenal team is playing (mens or womens)",
    )
    @app_commands.choices(
        team=[
            app_commands.Choice(name="Arsenal Men's", value="mens"),
            app_commands.Choice(name="Arsenal Women's", value="womens"),
        ]
    )
    @app_commands.checks.has_permissions(manage_channels=True)
    async def open_channel(
        self,
        interaction: discord.Interaction,
        channel: discord.TextChannel,
        team: app_commands.Choice[str],
    ):
        """
        Manually open a channel for an Arsenal match.

        This command gives the @everyone role permission to view and send messages
        in the specified channel when an Arsenal match is on.
        Requires Manage Channels permission.
        """
        everyone_role = interaction.guild.default_role

        await channel.set_permissions(
            everyone_role,
            view_channel=True,
            send_messages=True,
            reason=f"Opening channel for {team.name} match",
        )

        await interaction.response.send_message(
            f"✅ Channel {channel.mention} has been opened for the {team.name} match! "
            f"Everyone can now view and send messages.",
            ephemeral=True,
        )

        await channel.send(
            f"🔴⚪ **{team.name} Match Thread** 🔴⚪\n"
            f"This channel is now open for the match! Come on you Gunners!"
        )

    @app_commands.command(
        name="close_channel",
        description="Manually close a channel after an Arsenal match",
    )
    @app_commands.describe(channel="The channel to close")
    @app_commands.checks.has_permissions(manage_channels=True)
    async def close_channel(
        self, interaction: discord.Interaction, channel: discord.TextChannel
    ):
        everyone_role = interaction.guild.default_role

        await channel.set_permissions(
            everyone_role,
            view_channel=False,
            send_messages=False,
            reason="Closing channel after match",
        )

        await interaction.response.send_message(
            f"Channel {channel.mention} has been closed. "
            f"Only users with special permissions can now access it.",
            ephemeral=True,
        )

    @app_commands.command(
        name="match_status",
        description="Check when the next match is and the auto-open/close status",
    )
    @app_commands.checks.has_permissions(manage_channels=True)
    async def match_status(self, interaction: discord.Interaction):
        await interaction.response.defer(ephemeral=True)

        embed = discord.Embed(title="Match Channel Status", color=0x9C824A)

        if not self.match_channel_id:
            embed.description = "⚠️ No match channel configured. Use `/setup_match_channel` to set one up."
        else:
            channel = self.bot.get_channel(self.match_channel_id)
            if channel:
                embed.add_field(
                    name="Configured Channel", value=channel.mention, inline=False
                )
            else:
                embed.add_field(
                    name="Configured Channel",
                    value="⚠️ Channel not found (may have been deleted)",
                    inline=False,
                )

        mens_match = self.get_next_match_time("")
        if mens_match:
            match_time, opponent, competition = mens_match
            time_until = match_time - datetime.now(tz=UTC)

            if time_until.total_seconds() > 0:
                days = time_until.days
                hours = time_until.seconds // 3600
                minutes = (time_until.seconds // 60) % 60

                embed.add_field(
                    name="⚽ Next Men's Match",
                    value=f"**{opponent}**\n"
                    f"{competition}\n"
                    f"Kickoff: {match_time.strftime('%a %b %d at %H:%M UTC')}\n"
                    f"Time until: {days}d {hours}h {minutes}m",
                    inline=False,
                )

        womens_match = self.get_next_match_time("women")
        if womens_match:
            match_time, opponent, competition = womens_match
            time_until = match_time - datetime.now(tz=UTC)

            if time_until.total_seconds() > 0:
                days = time_until.days
                hours = time_until.seconds // 3600
                minutes = (time_until.seconds // 60) % 60

                embed.add_field(
                    name="⚽ Next Women's Match",
                    value=f"**{opponent}**\n"
                    f"{competition}\n"
                    f"Kickoff: {match_time.strftime('%a %b %d at %H:%M UTC')}\n"
                    f"Time until: {days}d {hours}h {minutes}m",
                    inline=False,
                )

        embed.add_field(
            name="Settings",
            value=f"Opens: {self.open_before_minutes} min before kickoff\n"
            f"Closes: {self.close_after_minutes} min after kickoff\n"
            f"Check interval: {self.check_interval_minutes} min",
            inline=False,
        )

        await interaction.followup.send(embed=embed, ephemeral=True)

    @open_channel.error
    @close_channel.error
    @setup_match_channel.error
    @match_status.error
    async def command_error(self, interaction: discord.Interaction, error):
        if isinstance(error, app_commands.errors.MissingPermissions):
            await interaction.response.send_message(
                "You don't have permission to use this command. You need the Manage Channels permission.",
                ephemeral=True,
            )
        else:
            await interaction.response.send_message(
                f"An error occurred: {str(error)}", ephemeral=True
            )


async def setup(bot):
    await bot.add_cog(MatchAdminCog(bot))
