import asyncio
import sys
from utils.logger import logger


class ShellCommands:
    """
    Group of Taskmaster shell commands.
    Each command interacts with the service handler and monitor.
    """

    def __init__(self, handler, monitor, shell):
        self.handler = handler
        self.monitor = monitor
        self.shell = shell

    # ------------------------------------------------------------------
    # Status
    # ------------------------------------------------------------------
    async def cmd_status(self, args=None):
        """Display current status of all services."""
        report = self.handler.status()
        print("Service status:")
        for name, data in report.items():
            states = ", ".join(data["states"])
            print(f" - [{name}] -> {states} (instances: {data['numprocs']})")
        logger.info("[Shell] Status command executed.")

    # ------------------------------------------------------------------
    # Start / Stop / Restart
    # ------------------------------------------------------------------
    async def cmd_start(self, args):
        """Start a specific service or all services."""
        if not args:
            print("Usage: start <service>|all")
            return
        target = args[0]
        if target == "all":
            logger.info("[Shell] Starting all services.")
            for name in self.handler.services.keys():
                await self.handler.start(name)
        else:
            if target not in self.handler.services:
                print(f"Service '{target}' not found.")
                logger.error("[Shell] Tried to start unknown service: %s", target)
                return
            logger.info("[Shell] Starting service '%s'.", target)
            await self.handler.start(target)
        print("Start command executed.")

    async def cmd_stop(self, args):
        """Stop a specific service or all services."""
        if not args:
            print("Usage: stop <service>|all")
            return
        target = args[0]
        if target == "all":
            logger.info("[Shell] Stopping all services.")
            for name in self.handler.services.keys():
                await self.handler.stop(name)
        else:
            if target not in self.handler.services:
                print(f"Service '{target}' not found.")
                logger.error("[Shell] Tried to stop unknown service: %s", target)
                return
            logger.info("[Shell] Stopping service '%s'.", target)
            await self.handler.stop(target)
        print("Stop command executed.")

    async def cmd_restart(self, args):
        """Restart a specific service or all services."""
        if not args:
            print("Usage: restart <service>|all")
            return
        target = args[0]
        if target == "all":
            logger.info("[Shell] Restarting all services.")
            for name in self.handler.services.keys():
                await self.handler.restart(name)
        else:
            if target not in self.handler.services:
                print(f"Service '{target}' not found.")
                logger.error("[Shell] Tried to restart unknown service: %s", target)
                return
            logger.info("[Shell] Restarting service '%s'.", target)
            await self.handler.restart(target)
        print("Restart command executed.")

    # ------------------------------------------------------------------
    # Reload
    # ------------------------------------------------------------------
    async def cmd_reload(self, args=None):
        """Reload configuration (SIGHUP equivalent)."""
        logger.info("[Shell] Reload command received.")
        print("Reloading configuration...")

        async def _do_reload():
            changed = await self.handler.reload(self.handler.config_path)
            if changed:
                await self.monitor.reload()
            logger.info("[Shell] Reload completed.")

        asyncio.create_task(_do_reload())
        print("Configuration reload in progress (non-blocking)...")

    # ------------------------------------------------------------------
    # Help / Exit
    # ------------------------------------------------------------------
    async def cmd_help(self, args=None):
        """Display list of available commands."""
        print(
            "\nAvailable commands:\n"
            " - status\n"
            " - start <service>|all\n"
            " - stop <service>|all\n"
            " - restart <service>|all\n"
            " - reload\n"
            " - exit | quit\n"
            " - help\n"
        )

    async def cmd_exit(self, args=None):
        """Exit Taskmaster shell and stop all services cleanly."""
        logger.info("[Shell] Exit command received.")
        print("Stopping all services and shutting down...")

        try:
            if hasattr(self.monitor, "stop"):
                await asyncio.wait_for(self.monitor.stop(), timeout=3.0)
        except asyncio.TimeoutError:
            logger.warning("[Shell] Monitor stop timed out, continuing shutdown.")

        try:
            if hasattr(self.handler, "delete"):
                await asyncio.wait_for(self.handler.delete(), timeout=3.0)
        except asyncio.TimeoutError:
            logger.warning("[Shell] Timeout while stopping services : forcing clean exit as per spec.")

        self.shell._running = False
        logger.info("[Shell] Taskmaster exited cleanly.")
        print("Shutdown complete.")
