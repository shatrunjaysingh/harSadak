"""Prints a snippet that sets Indicus up for this system, for an Indicus admin to paste
into the browser console on the Indicus page, signed in, in the chosen workspace.

Indicus's own screens do not (yet) show the workspace ID or make a key with the role
the document engine and Forensic AI need, so the snippet does three things with the
admin's own session, in the current workspace only:
  1. adds the 'traffic_frame' document type (the AI second look's questions)
  2. makes an API key with the 'skill_author' role: it may read pictures with the
     document engine and run Forensic AI, and cannot change workspace settings or members
  3. shows the workspace ID and the key (the key is shown once)

    uv run python -m scripts.indicus_setup
"""

import json

from app.services.image_check import TYPE

SNIPPET = """(async () => {
  const token = localStorage.getItem("agp.token"), ws = localStorage.getItem("agp.workspace");
  if (!token || !ws) return console.log("Sign in to Indicus and open the workspace first.");
  const h = {"Content-Type": "application/json", Authorization: "Bearer " + token, "X-Workspace-Id": ws};
  const type = __TYPE__;
  let r = await fetch("/api/v1/doc-engine/types/" + type.key, {method: "PUT", headers: h, body: JSON.stringify(type)});
  if (r.status === 404) r = await fetch("/api/v1/doc-engine/types", {method: "POST", headers: h, body: JSON.stringify(type)});
  if (!r.ok) return console.log("Could not add the document type:", r.status, await r.text());
  r = await fetch("/api/v1/auth/api-keys", {method: "POST", headers: h,
    body: JSON.stringify({name: "Traffic case system", role: "skill_author", workspace_id: ws})});
  if (!r.ok) return console.log("Could not make the key:", r.status, await r.text());
  const k = await r.json();
  console.log("Document type 'traffic_frame' is set up.\\n\\nWorkspace ID:  " + ws +
              "\\nAPI key:       " + k.key + "\\n\\nThe key is shown only now. Paste both into the traffic system, then clear this console.");
})();"""


if __name__ == "__main__":
    print(SNIPPET.replace("__TYPE__", json.dumps(TYPE, ensure_ascii=False)))
