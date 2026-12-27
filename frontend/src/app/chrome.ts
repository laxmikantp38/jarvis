import { createContext, useContext } from "react";

/** What the frame lends a page that draws its own top and bottom (the office): the menu and the message bar. */
export interface Chrome {
  openMenu: () => void;
  menuOpen: boolean;
  chat: boolean;
  setChat: (on: boolean) => void;
  /** Unread notices and waiting approvals. */
  waiting: number;
}
export const ChromeContext = createContext<Chrome>({ openMenu: () => {}, menuOpen: false, chat: false, setChat: () => {}, waiting: 0 });
export const useChrome = () => useContext(ChromeContext);
