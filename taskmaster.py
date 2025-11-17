import contextlib
import asyncio
import os
import signal
import sys
import yaml

from utils.config import Config, ConfigError
from utils.logger import logger
from core.service_handler import ServiceHandler
from core.service_monitor import ServiceMonitor
from core.shell import ControlShell


def parse_arguments():
    """
    Parse command-line arguments for Taskmaster.
    
    Supports:
        -f <path>, --config <path>, -c <path>: Configuration file path
        -l <level>, --loglevel <level>: Log level (DEBUG, INFO, WARNING, ERROR)
    
    Returns:
        tuple: (config_path, log_level)
    """
    config_path = "./config_examples/valid.yml"  # Default
    log_level = None
    
    i = 1
    while i < len(sys.argv):
        arg = sys.argv[i]
        
        # Configuration file argument
        if arg in ("-f", "--config", "-c", "--file"):
            if i + 1 >= len(sys.argv):
                print(f"Error: {arg} requires a file path argument", file=sys.stderr)
                print("Usage: taskmaster [-f <config_file>] [-l <log_level>]", file=sys.stderr)
                sys.exit(1)
            config_path = sys.argv[i + 1]
            i += 2
            
        # Log level argument
        elif arg in ("-l", "--loglevel"):
            if i + 1 >= len(sys.argv):
                print(f"Error: {arg} requires a log level argument", file=sys.stderr)
                print("Valid levels: DEBUG, INFO, WARNING, ERROR", file=sys.stderr)
                sys.exit(1)
            log_level = sys.argv[i + 1].upper()
            if log_level not in ("DEBUG", "INFO", "WARNING", "ERROR", "CRITICAL"):
                print(f"Error: Invalid log level '{log_level}'", file=sys.stderr)
                print("Valid levels: DEBUG, INFO, WARNING, ERROR, CRITICAL", file=sys.stderr)
                sys.exit(1)
            i += 2
            
        # Help flag
        elif arg in ("-h", "--help"):
            print("Taskmaster - Job Control Daemon")
            print("\nUsage:")
            print("  taskmaster [-f <config_file>] [-l <log_level>]")
            print("\nOptions:")
            print("  -f, --config, -c <file>   Path to configuration file (default: ./config_examples/valid.yml)")
            print("  -l, --loglevel <level>    Log level: DEBUG, INFO, WARNING, ERROR, CRITICAL")
            print("  -h, --help                Show this help message")
            print("\nSignals:")
            print("  SIGHUP                    Reload configuration")
            print("  SIGINT (Ctrl+C)           Graceful shutdown")
            sys.exit(0)
            
        # Unknown argument
        else:
            print(f"Error: Unknown argument '{arg}'", file=sys.stderr)
            print("Use -h or --help for usage information", file=sys.stderr)
            sys.exit(1)
    
    return config_path, log_level


async def main():
    """Main Taskmaster entry point."""
    
    # Parse command-line arguments
    config_path, log_level = parse_arguments()
    
    # Set log level if specified
    if log_level:
        logger.setLevel(log_level)
        logger.info(f"Log level set to {log_level}")
    
    try:
        # Load and validate configuration
        config = Config(config_path)
        logger.info(f"Configuration loaded successfully from: {config_path}")
        
    except FileNotFoundError as e:
        logger.error("Configuration file not found: %s", config_path)
        print(f"\nError: Configuration file not found: {config_path}", file=sys.stderr)
        print("Please provide a valid configuration file with -f option", file=sys.stderr)
        return
        
    except ConfigError as e:
        logger.error("Configuration error: %s", e)
        print(f"\nConfiguration Error: {e}", file=sys.stderr)
        return
        
    except yaml.YAMLError as e:
        logger.error("YAML parsing error: %s", e)
        print(f"\nYAML Error: Invalid YAML syntax in configuration file", file=sys.stderr)
        print(f"Details: {e}", file=sys.stderr)
        return
        
    except Exception as e:
        logger.error("Fatal error loading configuration: %s", e)
        print(f"\nFatal error: {e}", file=sys.stderr)
        return

    try:
        # Initialize services and monitoring components
        handler = ServiceHandler(
            config.services,
            email=config.email,
            config_path=config_path,
        )
        global handler_ref
        handler_ref = handler
        monitor = ServiceMonitor(handler)
        
        logger.info("Taskmaster initialized successfully")
        
        # Start autostart services
        logger.info("Starting autostart services...")
        await handler.autostart()
        
        # Launch service monitoring loop
        logger.info("Starting service monitor...")
        await monitor.start()
        
        # Launch control shell
        logger.info("Launching control shell...")
        shell = ControlShell(handler, monitor)
        await shell.run()
        
    except Exception as e:
        logger.error("Fatal error during initialization: %s", e)
        print(f"\nFatal error: {e}", file=sys.stderr)
        return


if __name__ == "__main__":
    stop_event = asyncio.Event()
    reload_event = asyncio.Event()
    handler_ref = None  # store handler reference for SIGHUP reload
    shutdown_in_progress = False  # Flag to prevent multiple shutdowns

    def handle_sigint(sig, frame):
        """Handle SIGINT cleanly (Ctrl+C)."""
        global shutdown_in_progress
        if shutdown_in_progress:
            # Already shutting down, ignore additional signals
            return
        shutdown_in_progress = True
        print("\nReceived SIGINT (Ctrl+C), shutting down gracefully...")
        logger.info("Received SIGINT, initiating graceful shutdown")
        stop_event.set()

    def handle_sighup(sig, frame):
        """Handle SIGHUP -> trigger configuration reload."""
        print("\nReceived SIGHUP: reloading configuration...")
        logger.info("Received SIGHUP, triggering configuration reload")
        reload_event.set()

    # Register signal handlers
    signal.signal(signal.SIGINT, handle_sigint)
    signal.signal(signal.SIGHUP, handle_sighup)
    
    logger.info("Signal handlers registered (SIGINT, SIGHUP)")

    async def main_with_signal():
        """Run main() and handle clean cancellation + reload."""
        global handler_ref
        try:
            main_task = asyncio.create_task(main())
            stop_task = asyncio.create_task(stop_event.wait())
            reload_task = asyncio.create_task(reload_event.wait())

            while True:
                done, pending = await asyncio.wait(
                    [main_task, stop_task, reload_task],
                    return_when=asyncio.FIRST_COMPLETED,
                )

                if stop_task in done:
                    # Graceful shutdown
                    logger.info("Received stop signal, shutting down...")
                    print("\nShutting down all services...")
                    
                    # Stop all services gracefully
                    if handler_ref:
                        try:
                            await handler_ref.delete()  # FIX: Changed from stop_all() to delete()
                        except Exception as e:
                            logger.error("Error stopping services: %s", e)
                    
                    # Cancel all remaining tasks
                    for task in pending:
                        task.cancel()
                        with contextlib.suppress(asyncio.CancelledError):
                            await task
                    
                    logger.info("Taskmaster shutdown complete")
                    print("Taskmaster stopped.")
                    return  # Exit cleanly

                if reload_task in done:
                    # Trigger reload logic (non-blocking)
                    reload_event.clear()
                    if handler_ref is not None:
                        print("Reloading configuration (via SIGHUP)...")
                        try:
                            changed = await handler_ref.reload(handler_ref.config_path)
                            if changed:
                                logger.info("Configuration reloaded successfully (SIGHUP).")
                                print("Configuration reloaded successfully.")
                            else:
                                logger.info("No configuration changes detected (SIGHUP).")
                                print("No configuration changes detected.")
                        except FileNotFoundError as e:
                            error_msg = f"Configuration file not found during reload: {e}"
                            logger.error(error_msg)
                            print(f"Error: {error_msg}", file=sys.stderr)
                        except ConfigError as e:
                            error_msg = f"Configuration error during reload: {e}"
                            logger.error(error_msg)
                            print(f"Error: {error_msg}", file=sys.stderr)
                        except Exception as e:
                            error_msg = f"Unexpected error during SIGHUP reload: {e}"
                            logger.error(error_msg)
                            print(f"Error: {error_msg}", file=sys.stderr)
                    else:
                        logger.warning("Received SIGHUP before handler initialization.")
                        print("Warning: Cannot reload - handler not initialized yet.")
                    
                    # Relaunch reload_task to continue listening for future SIGHUPs
                    reload_task = asyncio.create_task(reload_event.wait())

                # Check if main_task completed
                if main_task in done:
                    # Main task finished (shell exited)
                    logger.info("Main task completed.")
                    
                    # Cancel remaining tasks
                    for task in pending:
                        task.cancel()
                        with contextlib.suppress(asyncio.CancelledError):
                            await task
                    
                    return

            logger.info("All tasks completed successfully.")

        except asyncio.CancelledError:
            logger.info("Main task was cancelled.")
        except Exception as e:
            logger.error("Fatal error in main: %s", e)
            print(f"Fatal error: {e}", file=sys.stderr)
        finally:
            # Cancel all remaining tasks
            tasks = [t for t in asyncio.all_tasks() if t is not asyncio.current_task()]
            for task in tasks:
                task.cancel()
            # Wait for cancellation to complete
            if tasks:
                await asyncio.gather(*tasks, return_exceptions=True)
            
            logger.info("Taskmaster event loop cleanup complete.")

    try:
        logger.info("Starting Taskmaster...")
        asyncio.run(main_with_signal())
    except KeyboardInterrupt:
        print("\nInterrupted by user. Exiting.")
        logger.info("Interrupted by user (KeyboardInterrupt).")
    except Exception as e:
        logger.error("Fatal error outside asyncio: %s", e)
        print(f"Fatal error: {e}", file=sys.stderr)
        sys.exit(1)