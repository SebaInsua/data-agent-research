import { verifyToolInventory } from './qwen-policy.mjs';

/**
 * Register a startup guard without reading ExtensionAPI actions during factory load.
 * Pi reports extension hook errors and continues, so an inventory mismatch must
 * explicitly deactivate every tool rather than relying on a thrown error.
 *
 * The fail-closed inventory check applies ONLY to the isolated Qwen analysis
 * child process (spawned by /qwen-analysis with QWEN_ANALYSIS_CHILD=1).
 * In any other session sharing this project cwd (orchestrator, Hermes-driven
 * work), the guard is a no-op so it cannot deactivate the parent's tool loadout.
 */
export function registerQwenToolInventoryGuard(pi, logger = console) {
  pi.on('session_start', async () => {
    if (process.env.QWEN_ANALYSIS_CHILD !== '1') {
      return;
    }
    try {
      const inventoryCheck = verifyToolInventory(pi.getActiveTools());
      logger.log('[Qwen-Tools] Tool inventory verified:', inventoryCheck.verified);
    } catch (error) {
      const errorMessage = error instanceof Error ? error.message : String(error);
      logger.error('[Qwen-Tools] INVENTORY CHECK FAILED - disabling all active tools');
      logger.error('[Qwen-Tools] Error:', errorMessage);
      pi.setActiveTools([]);
    }
  });
}