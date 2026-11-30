import { t } from './i18n';

export type MessageKind = 'info' | 'ok' | 'err';

/** A link offered after a message's text (e.g. *Translate now*). */
export interface MessageAction {
  label: string;
  href: string;
}

export interface Message {
  text: string;
  kind: MessageKind;
  action?: MessageAction;
}

/**
 * How long an ok or info message stays in the status line before it fades. Errors stay until cleared, and so does a
 * message with an action (until the next message replaces it), so its link stays there to click.
 */
export const MESSAGE_FADE_MS = 6000;

/** The one pending fade. Every say and clear replaces it, so an old timer never clears a newer message. */
let fadeTimer: ReturnType<typeof setTimeout> | undefined;

function cancelFade(): void {
  if (fadeTimer !== undefined) clearTimeout(fadeTimer);
  fadeTimer = undefined;
}

export const messages = $state<{
  current: Message | null;
  say: (text: string, kind?: MessageKind, action?: MessageAction) => void;
  clear: () => void;
  /** Clears the status line only while it shows the "Working…" of a request now dropped. */
  clearWorking: () => void;
  /** Clears the status line only while its message carries an action (its link may belong to another project). */
  clearAction: () => void;
}>({
  current: null,
  say(text, kind = 'info', action) {
    cancelFade();
    messages.current = action ? { text, kind, action } : { text, kind };
    // "Working…" stays until the request ends, so it never fades.
    if (kind !== 'err' && !action && text !== t('corpus.working')) {
      fadeTimer = setTimeout(() => {
        fadeTimer = undefined;
        messages.current = null;
      }, MESSAGE_FADE_MS);
    }
  },
  clear() {
    cancelFade();
    messages.current = null;
  },
  clearAction() {
    if (messages.current?.action) messages.clear();
  },
  clearWorking() {
    if (messages.current?.kind === 'info' && messages.current.text === t('corpus.working')) messages.current = null;
  },
});
