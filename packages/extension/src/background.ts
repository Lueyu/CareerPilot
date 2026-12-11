import {
  captureActiveTab,
  handleExternalMessage,
  type ChromeApiLike,
  type ChromeMessageSenderLike,
} from "./capture";
import { clearPairingState, completeExtensionPairing, loadPairingState } from "./pairing";

export interface InternalPopupMessage {
  type?: string;
  code?: string;
  apiOrigin?: string;
  deviceName?: string;
}

export function registerExtensionListeners(
  explicitChrome?: ChromeApiLike,
  fetchFn?: typeof fetch,
): {
  onExternal: (
    message: unknown,
    sender: ChromeMessageSenderLike,
    sendResponse: (response: unknown) => void,
  ) => boolean;
  onInternal: (
    message: unknown,
    sender: ChromeMessageSenderLike,
    sendResponse: (response: unknown) => void,
  ) => boolean;
} {
  const chromeApi = explicitChrome || (globalThis as { chrome?: ChromeApiLike }).chrome;
  if (!chromeApi?.runtime) {
    throw new Error("chrome.runtime is unavailable");
  }

  const onExternal = (
    message: unknown,
    sender: ChromeMessageSenderLike,
    sendResponse: (response: unknown) => void,
  ): boolean => {
    void handleExternalMessage(message, sender, { chromeApi, fetchFn })
      .then((res) => sendResponse(res))
      .catch((err) =>
        sendResponse({
          ok: false,
          error_code: "UNEXPECTED_ERROR",
          error: err instanceof Error ? err.message : "Extension error",
        }),
      );
    return true;
  };

  const onInternal = (
    rawMessage: unknown,
    sender: ChromeMessageSenderLike,
    sendResponse: (response: unknown) => void,
  ): boolean => {
    if (chromeApi.runtime?.id && sender?.id && sender.id !== chromeApi.runtime.id) {
      sendResponse({ ok: false, error_code: "ORIGIN_NOT_ALLOWED", error: "Invalid internal sender" });
      return false;
    }
    const msg = (rawMessage && typeof rawMessage === "object" ? rawMessage : {}) as InternalPopupMessage;

    const run = async (): Promise<unknown> => {
      if (msg.type === "IB_POPUP_STATUS") {
        const state = await loadPairingState(chromeApi.storage?.local);
        return {
          ok: true,
          paired: state.paired,
          apiOrigin: state.apiOrigin,
          deviceName: state.deviceName,
          scopes: state.scopes,
          pairedAt: state.pairedAt,
        };
      }
      if (msg.type === "IB_POPUP_PAIR") {
        const state = await completeExtensionPairing({
          code: msg.code || "",
          apiOrigin: msg.apiOrigin || "",
          deviceName: msg.deviceName,
          storage: chromeApi.storage?.local,
          fetchFn,
        });
        return {
          ok: true,
          paired: state.paired,
          apiOrigin: state.apiOrigin,
          deviceName: state.deviceName,
          scopes: state.scopes,
        };
      }
      if (msg.type === "IB_POPUP_UNPAIR") {
        await clearPairingState(chromeApi.storage?.local);
        return { ok: true, paired: false };
      }
      if (msg.type === "IB_POPUP_CAPTURE_ACTIVE") {
        return await captureActiveTab({ chromeApi, fetchFn });
      }
      return { ok: false, error_code: "UNKNOWN_MESSAGE_TYPE", error: "Unsupported popup action" };
    };

    void run()
      .then((res) => sendResponse(res))
      .catch((err) =>
        sendResponse({
          ok: false,
          error_code: "POPUP_ACTION_FAILED",
          error: err instanceof Error ? err.message : "操作失败",
        }),
      );
    return true;
  };

  chromeApi.runtime.onMessageExternal?.addListener(onExternal);
  chromeApi.runtime.onMessage?.addListener(onInternal);
  return { onExternal, onInternal };
}

if (typeof (globalThis as { chrome?: ChromeApiLike }).chrome?.runtime?.onMessageExternal?.addListener === "function") {
  registerExtensionListeners();
}
