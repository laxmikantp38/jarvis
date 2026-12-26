import { useState } from "react";
import { Action } from "../../components/Action";
import { Form } from "../../components/Form";
import { FIELD, Table } from "../../components/kit";
import { Badge, Card, Empty } from "../../components/ui";
import { YouTubeConnect } from "../../components/YouTubeConnect";
import { change } from "../../lib/api";
import type { SocialAccount, WorkspaceDoc } from "../../lib/workspaceTypes";

function CredentialRow({ workspace, brand, account, done }: { workspace: string; brand: string; account: SocialAccount; done: (m: string) => void }) {
  const [value, setValue] = useState("");
  if (account.platform === "youtube" && brand) return <YouTubeRow brand={brand} account={account} done={done} />;
  const url = `/api/workspaces/${encodeURIComponent(workspace)}/accounts/${encodeURIComponent(account.platform)}/credential`;
  return (
    <tr className="align-top">
      <td className="px-2 py-2 capitalize">{account.platform}</td>
      <td className="px-2 py-2">{account.handle}</td>
      <td className="px-2 py-2">
        <a className="text-cyan underline" href={account.url} target="_blank" rel="noreferrer">open</a>
      </td>
      <td className="px-2 py-2"><Badge tone={account.connected ? "ok" : "dim"}>{account.connected ? "connected" : "not connected"}</Badge></td>
      <td className="px-2 py-2">
        <Form submit={() => change("POST", url, { value })} onDone={done} label="Store token" reset={() => setValue("")}>
          <input
            type="password" autoComplete="off" aria-label={`${account.platform} token`} value={value}
            onChange={(e) => setValue(e.target.value)} placeholder="paste token (write-only)" className={`${FIELD} w-56`}
          />
        </Form>
      </td>
      <td className="px-2 py-2">
        <Action label="Forget" confirm={`Forget the stored ${account.platform} token?`} run={() => change("DELETE", url)} done={done} />
      </td>
    </tr>
  );
}

/** YouTube connects with Google's sign-in, not a pasted token. */
function YouTubeRow({ brand, account, done }: { brand: string; account: SocialAccount; done: (m: string) => void }) {
  return (
    <tr className="align-top">
      <td className="px-2 py-2">YouTube</td>
      <td className="px-2 py-2">{account.handle}</td>
      <td className="px-2 py-2">
        <a className="text-cyan underline" href={account.url} target="_blank" rel="noreferrer">open</a>
      </td>
      <td className="px-2 py-2"><Badge tone={account.connected ? "ok" : "dim"}>{account.connected ? "connected" : "not connected"}</Badge></td>
      <td className="px-2 py-2" colSpan={2}><YouTubeConnect brand={brand} done={done} /></td>
    </tr>
  );
}

export function Settings({ doc, done }: { doc: WorkspaceDoc; done: (message: string) => void }) {
  const p = doc.project;
  const fields: [string, string][] = [
    ["Key", p.key], ["Name", p.name], ["Division", p.division || "none"], ["Status", p.status],
    ["Site", p.site || "none"], ["Repository", p.repo || "none"], ["Marketing brand", p.brand || "none"], ["Objective", p.objective],
  ];
  return (
    <div className="space-y-4">
      <Card accent="#00BFFF" title="Workspace fields">
        <dl className="grid gap-x-6 gap-y-2 text-sm sm:grid-cols-2">
          {fields.map(([k, v]) => (
            <div key={k} className="flex justify-between gap-3 border-b border-white/5 py-1.5">
              <dt className="text-ink-dim">{k}</dt>
              <dd className="text-right">{v}</dd>
            </div>
          ))}
        </dl>
        <p className="mt-3 text-xs text-ink-dim">These come from the configuration and are changed there.</p>
      </Card>
      <Card accent="#00BFFF" title="Social accounts">
        {doc.social_accounts.length === 0 ? (
          <Empty>No social accounts are registered for this workspace.</Empty>
        ) : (
          <Table heads={["Platform", "Handle", "Link", "State", "Token", ""]}>
            {doc.social_accounts.map((a) => <CredentialRow key={`${a.credential}|${a.platform}|${a.url}`} workspace={p.key} brand={p.brand} account={a} done={done} />)}
          </Table>
        )}
        <p className="mt-3 text-xs text-ink-dim">
          A token goes to the keychain and is never shown again. YouTube connects with Google's sign-in
          (it opens in your browser); its refresh token is kept the same way. This account can only be used by {p.name};
          nothing is ever posted to another workspace.
        </p>
      </Card>
    </div>
  );
}
