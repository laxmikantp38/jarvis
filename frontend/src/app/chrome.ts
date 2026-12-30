import { createContext, useContext } from "react";

/** What the frame lends the pages, its header and its footer: the message bar and what waits. */
export interface Chrome {
  chat: boolean;
  setChat: (on: boolean) => void;
  /** Unread notices and waiting approvals. */
  waiting: number;
  /** Replies nobody has read yet. */
  unread: number;
  setUnread: (n: number) => void;
}
export const ChromeContext = createContext<Chrome>({ chat: false, setChat: () => {}, waiting: 0, unread: 0, setUnread: () => {} });
export const useChrome = () => useContext(ChromeContext);
