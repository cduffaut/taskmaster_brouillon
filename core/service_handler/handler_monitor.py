import asyncio
from utils.logger import logger


class MonitorMixin:
    """Background monitoring loop for detecting crashes and handling autorestart logic."""

    async def monitor(self):
        logger.info("Monitor loop started.")
        while True:
            try:
                async with self._lock:
                    for name, instances in self.services.items():
                        cfg = self.service_configs[name]
                        mode = cfg.get("autorestart", "never")
                        exitcodes = cfg.get("exitcodes", [0])
                        max_retries = cfg.get("startretries", 0)

                        for i, inst in enumerate(instances):
                            proc = inst.process
                            if not proc:
                                continue

                            # --- Process encore vivant â†’ rien Ã  faire
                            if proc.poll() is None:
                                continue


                            # Skip processes already in terminal state to avoid log spam
                            if getattr(inst, "state", None) in ("stopped", "backoff"):
                                continue
                            code = proc.returncode
                            expected = code in exitcodes
                            should_restart = (
                                mode == "always"
                                or (mode == "unexpected" and not expected)
                            )

                            # --- Cas 1 : le service nâ€™a jamais atteint lâ€™Ã©tat running
                            if not getattr(inst, "ever_running", False):
                                if expected:
                                    # Sortie normale et attendue
                                    logger.info(
                                        "Service '%s' instance %d exited early with expected code %s â€” no restart needed.",
                                        name, i, code,
                                    )
                                    inst.state = "stopped"
                                    continue

                                # Crash prÃ©maturÃ© (pendant starttime)
                                inst._restart_attempts = getattr(inst, "_restart_attempts", 0) + 1
                                if inst._restart_attempts > max_retries:
                                    logger.error(
                                        "Service '%s' instance %d failed to start properly %d times â€” giving up.",
                                        name, i, inst._restart_attempts,
                                    )
                                    inst.state = "backoff"
                                    continue

                                if should_restart:
                                    logger.warning(
                                        "Service '%s' instance %d crashed early (code=%s). Restarting attempt %d/%d...",
                                        name, i, code, inst._restart_attempts, max_retries,
                                    )
                                    await asyncio.sleep(1.0)
                                    try:
                                        await inst.start()
                                    except Exception as e:
                                        logger.error(
                                            "Failed to restart '%s' instance %d: %s",
                                            name, i, e,
                                        )
                                continue

                            # --- Cas 2 : le service avait tourné normalement
                            if expected:
                                # Exit normal
                                if should_restart:
                                    # autorestart=always → redémarre même si code attendu
                                    inst._restart_attempts = getattr(inst, "_restart_attempts", 0)
                                    if inst._restart_attempts < max_retries:
                                        inst._restart_attempts += 1
                                        logger.info(
                                            "Service '%s' instance %d exited normally (code=%s). Restarting (autorestart=always) attempt %d/%d...",
                                            name, i, code, inst._restart_attempts, max_retries,
                                        )
                                        await asyncio.sleep(0.3)
                                        try:
                                            await inst.start()
                                        except Exception as e:
                                            logger.error(
                                                "Failed to restart '%s' instance %d: %s",
                                                name, i, e,
                                            )
                                    else:
                                        logger.error(
                                            "Service '%s' instance %d exceeded restart limit (%d attempts).",
                                            name, i, max_retries,
                                        )
                                        inst.state = "backoff"
                                else:
                                    # Exit normal, pas de restart
                                    logger.info(
                                        "Service '%s' instance %d exited normally (code=%s).",
                                        name, i, code,
                                    )
                                    inst.state = "stopped"
                                continue


                            # Crash inattendu
                            inst._restart_attempts = getattr(inst, "_restart_attempts", 0)
                            if should_restart:
                                if inst._restart_attempts < max_retries:
                                    inst._restart_attempts += 1
                                    logger.warning(
                                        "Service '%s' instance %d died unexpectedly (code=%s). Restarting attempt %d/%d...",
                                        name, i, code, inst._restart_attempts, max_retries,
                                    )
                                    await asyncio.sleep(0.3)
                                    try:
                                        await inst.start()
                                    except Exception as e:
                                        logger.error(
                                            "Failed to restart '%s' instance %d: %s",
                                            name, i, e,
                                        )
                                else:
                                    logger.error(
                                        "Service '%s' instance %d exceeded restart limit (%d attempts).",
                                        name, i, max_retries,
                                    )
                                    inst.state = "backoff"
                            else:
                                # autorestart=never ou crash attendu
                                logger.info(
                                    "Service '%s' instance %d stopped (code=%s). No restart (mode=%s).",
                                    name, i, code, mode,
                                )
                                inst.state = "stopped"

                await asyncio.sleep(1)

            except asyncio.CancelledError:
                logger.info("Monitor loop cancelled.")
                break

            except Exception as e:
                logger.error("Error in monitor loop: %s", e)
                await asyncio.sleep(1)