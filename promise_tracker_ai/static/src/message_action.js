import { registerMessageAction } from "@mail/core/common/message_actions";
import { _t } from "@web/core/l10n/translation";

// "Promise" in the message actions: turns the message into a tracked promise.
registerMessageAction("pt-promise", {
    condition: ({ message }) => Boolean(message.id && message.thread?.model && message.thread.model !== "discuss.channel"),
    icon: "fa fa-handshake-o",
    name: _t("Track as Promise"),
    onSelected: async ({ message, owner }) => {
        const env = owner.env;
        const action = await env.services.orm.call("pt.promise", "action_new_from_message", [message.id]);
        owner.optionsDropdown?.close?.();
        await env.services.action.doAction(action);
    },
    sequence: 70,
});
