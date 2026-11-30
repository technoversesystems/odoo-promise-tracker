/** @odoo-module */
import { messageActionsRegistry } from "@mail/core/common/message_actions";
import { _t } from "@web/core/l10n/translation";

// "Track as Promise" in the message actions: turns the message into a tracked promise.
messageActionsRegistry.add("pt-promise", {
    condition: (component) => Boolean(component.props.message.id && component.props.thread?.model && component.props.thread.model !== "discuss.channel"),
    icon: "fa fa-handshake-o",
    title: _t("Track as Promise"),
    onClick: async (component) => {
        const action = await component.env.services.orm.call("pt.promise", "action_new_from_message", [component.props.message.id]);
        await component.env.services.action.doAction(action);
    },
    sequence: 70,
});
