/** What /api/computer answers: the quick computer commands on this PC. */
export interface Running {
  tool: string;
  target: string;
  source: string;
  seconds: number;
}

export interface ComputerAction {
  id: string;
  at: string;
  tool: string;
  status: "done" | "unverified" | "failed" | "refused";
  evidence: string;
  took_ms: number;
}

export interface Capability {
  label: string;
  available: boolean;
  note: string;
}

export interface Computer {
  enabled: boolean;
  held: string;
  running: Running[];
  recent: ComputerAction[];
  capabilities: Capability[];
  folders: string[];
}

export const TOOL_LABEL: Record<string, string> = {
  "desktop.open": "Open app",
  "desktop.window": "Window",
  "browser.open": "Open site",
  "browser.search": "Web search",
  "browser.tabs": "Tabs",
  "browser.go": "Back / forward",
  "browser.scroll": "Scroll",
  "browser.close": "Close browser",
  "media.play": "Play",
  "media.control": "Player",
  "files.find": "Find files",
  "files.large": "Large files",
  "files.usage": "Disk space",
  "system.info": "System status",
  "system.screenshot": "Screenshot",
};
