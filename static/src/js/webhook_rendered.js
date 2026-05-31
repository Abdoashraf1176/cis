/** @odoo-module **/
import { browser } from "@web/core/browser/browser";
import { registry } from "@web/core/registry";

// Define service
export const pageRefreshService = {
    dependencies: ["bus_service"],
    start(env, { bus_service }) {
        console.log("Registering bus service for page refresh");

        // Subscribe to bus event
        bus_service.subscribe("page_refresh", ({ model_name }) => {
            console.log("Received page refresh notification");
            if (browser.location.href.includes(`model=${model_name}`)) {
                reloadOnIncomingWebhooks();
            } else {
                console.log("Cannot locate the correct page");
            }
        });

        bus_service.subscribe("lead_page_refresh", ({ model_name }) => {
            console.log("Received page refresh notification");
            if (browser.location.href.includes(`model=${model_name}`)) {
                reloadOnIncomingWebhooks();
            } else {
                console.log("Cannot locate the correct page");
            }
        });

        function reloadOnIncomingWebhooks() {
            // Access the action service directly from env.
            const actionService = env.services.action;

            // Remove the '#' character
            const hash = window.location.hash.slice(1);
            const urlParams = new URLSearchParams(hash);

            // Check for save button and save if needed
            const saveButton = document.querySelector('.o_form_button_save');
            let needsDelay = false;

            if (saveButton && !saveButton.disabled && saveButton.style.display !== 'none') {
                console.log("Found save button, clicking it...");
                saveButton.click();
                needsDelay = true; // Set flag to add delay for save completion
            }

            // Function to execute reload after potential save delay
            const executeReload = () => {
                console.log("Executing full reload to update counts and data");

                // Get current action to reload it completely
                const currentController = actionService.currentController;

                if (currentController && currentController.action) {
                    const action = currentController.action;
                    console.log("Reloading action:", action);

                    // Reload the entire action to refresh counts and tree view
                    actionService.doAction(action, {
                        clearBreadcrumbs: false,
                        stackPosition: 'replaceCurrentAction',
                    });
                } else {
                    // Fallback: try to get action from URL
                    const action_id = urlParams.get('action');
                    if (action_id) {
                        console.log("Reloading action by ID:", action_id);
                        actionService.doAction(parseInt(action_id), {
                            clearBreadcrumbs: false,
                        });
                    } else {
                        // Last resort: full page reload
                        console.log("Falling back to full page reload");
                        window.location.reload();
                    }
                }
            };

            // If we clicked save button, wait for save to complete before reload
            if (needsDelay) {
                console.log("Waiting for save to complete before reload...");
                setTimeout(executeReload, 1500); // Wait 1.5 seconds for save to complete
            } else {
                console.log("No save needed, reloading immediately");
                executeReload();
            }
        }
    },
};

// Register the service
registry.category("services").add("pageRefresh", pageRefreshService);