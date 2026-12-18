/**
 * "I noticed you keep doing this by hand": the automation finder's card in the chat (backend automine.py).
 * Take it over sends the idea's ready request to Zuvo as if typed; Show me once starts "watch me"; Not useful hides
 * that idea for good (action automation_idea_dismiss).
 *
 * Events: {type: "automation_idea", idea}, {type: "automation_idea_dismissed", id}.
 *
 * Plain script like receipt-ui.ts: no import/export, every top-level name starts with `ami`, and it calls
 * renderer.ts's `send`/`submitText` only inside functions. renderer.ts calls amiHandle() for every message.
 */

interface AmiIdea { id: string; kind: "pingpong" | "routine"; title: string; detail: string; ask: string }

function amiCard(idea: AmiIdea): HTMLElement {
  const card = document.createElement("div");
  card.className = "msg idea";
  card.dataset.idea = idea.id;
  card.dir = "auto";
  const kicker = document.createElement("div");
  kicker.className = "ami-kicker";
  kicker.textContent = "I noticed something I could do for you";
  const title = document.createElement("strong");
  title.textContent = idea.title;
  const detail = document.createElement("div");
  detail.className = "ami-detail";
  detail.textContent = idea.detail;
  const row = document.createElement("div");
  row.className = "ami-actions";
  const button = (label: string, cls: string, act: () => void) => {
    const b = document.createElement("button");
    b.type = "button";
    b.className = cls;
    b.textContent = label;
    b.addEventListener("click", () => {
      act();
      row.querySelectorAll("button").forEach((x) => ((x as HTMLButtonElement).disabled = true));
    });
    row.appendChild(b);
  };
  button("Take it over", "ami-take primary", () => submitText(idea.ask, false));
  button("Show me once", "ami-show", () => submitText("Watch me: I'll show you once how I do this. " + idea.detail, false));
  button("Not useful", "ami-dismiss", () => send({ type: "action", name: "automation_idea_dismiss", args: { id: idea.id } }));
  card.append(kicker, title, detail, row);
  return card;
}

function amiHandle(m: any) {
  if (m.type === "automation_idea" && m.idea && typeof m.idea.id === "string") {
    const stream = document.getElementById("stream");
    if (!stream || [...stream.querySelectorAll<HTMLElement>(".idea")].some((c) => c.dataset.idea === m.idea.id)) return;
    stream.appendChild(amiCard(m.idea as AmiIdea));
    stream.scrollTop = stream.scrollHeight;
  } else if (m.type === "automation_idea_dismissed") {
    const card = [...document.querySelectorAll<HTMLElement>(".idea")].find((c) => c.dataset.idea === m.id);
    if (card) {
      const d = card.querySelector(".ami-detail");
      if (d) d.textContent = "Okay, I won't suggest this one again.";
    }
  }
}
