import asyncio
from utils.logger import logger
from .shell_commands import ShellCommands


class ControlShell:
    """
    Interactive control shell for Taskmaster.
    Provides a non-blocking command interface to manage services.
    """

    def __init__(self, handler, monitor):
        self.handler = handler
        self.monitor = monitor
        self._running = True
        self._prompt = "> "
        self.commands = ShellCommands(handler, monitor, self)

    # ------------------------------------------------------------------
    # Main loop
    # ------------------------------------------------------------------
    async def run(self):
        """Run the interactive shell loop."""
        logger.info("[Shell] Control shell started.")
        print("Welcome to Taskmaster shell. Type 'help' for commands.\n")

        try:
            while self._running:
                try:
                    # flush any pending log output before showing prompt
                    print("", flush=True)
                    command = await asyncio.to_thread(input, self._prompt)
                    command = command.strip()
                    if not command:
                        continue
                    await self.handle_command(command)
                except (EOFError, KeyboardInterrupt):
                    print("\nExiting Taskmaster shell...")
                    await self.commands.cmd_exit()
                except Exception as e:
                    logger.error("[Shell] Unexpected error: %s", e)
                    print(f"Error: {e}")
        except asyncio.CancelledError:
            # Shell task was cancelled (e.g., via Ctrl+C from signal handler)
            logger.info("[Shell] Shell task cancelled, exiting gracefully.")
            self._running = False
            # Don't re-raise, exit cleanly

    # ------------------------------------------------------------------
    # Command dispatcher
    # ------------------------------------------------------------------
    async def handle_command(self, command: str):
        """Dispatch user input to the corresponding shell command."""
        parts = command.split()
        cmd = parts[0].lower()
        args = parts[1:]

        mapping = {
            "status": self.commands.cmd_status,
            "start": self.commands.cmd_start,
            "stop": self.commands.cmd_stop,
            "restart": self.commands.cmd_restart,
            "reload": self.commands.cmd_reload,
            "exit": self.commands.cmd_exit,
            "quit": self.commands.cmd_exit,
            "help": self.commands.cmd_help,
        }

        if cmd in mapping:
            await mapping[cmd](args)
        else:
            print(f"Unknown command: {cmd}")
            print("Type 'help' to see available commands.")
            logger.warning("[Shell] Unknown command: %s", cmd)