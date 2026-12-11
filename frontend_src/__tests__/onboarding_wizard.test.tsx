/**
 * The setup wizard keeps its original steps with three changes: Install
 * Phoenix leads the stepper as a completed step, the choice between Agent
 * Chat and an external app is step 2 and where the wizard opens, and every
 * Back goes to the step before it in the new order. Each step reports itself
 * for the Guide. Mounted again during a run, as a change of layout does, it
 * resumes at the same step with the key it created.
 */

import { beforeEach, describe, expect, it, vi } from "vitest";
import { act, fireEvent, render, screen, waitFor, within } from "@testing-library/react";
import type { PermissionTree } from "../types";

const mocks = vi.hoisted(() => ({
  getEntityTree: vi.fn(),
  getSettings: vi.fn(),
  createAccessKey: vi.fn(),
  patchAccessKey: vi.fn(),
  getAccessKeyConnection: vi.fn(),
  getAccessKeyOAuth: vi.fn(),
  getAgentCliProviders: vi.fn(),
  listAccessKeys: vi.fn().mockResolvedValue([]),
}));

vi.mock("../api", () => ({ api: mocks, ApiError: class extends Error {} }));
vi.mock("../components/EntityTree", () => ({
  EntityTree: ({ onPermissionsChange }: { onPermissionsChange: (tree: PermissionTree) => void }) => (
    <button type="button" onClick={() => onPermissionsChange({ domains: {}, devices: {}, entities: { "light.desk": { state: "GREEN", hint: null } } })}>Grant desk</button>
  ),
}));
vi.mock("../components/ConnectInstructions", () => ({
  ConnectInstructions: () => <div>Connection instructions</div>,
  CopyCodeBox: () => null,
}));

import { OnboardingWizard } from "../views/OnboardingWizard";
import { WizardGuideContext, type WizardGuideStep } from "../shell/guide";
import { WizardProgressContext, type WizardProgress } from "../views/wizardProgress";
import { WorkspaceVisibleContext } from "../shell/visibility";
import { DisplayModeContext } from "../ui/ActionButton";
import { getDurable, setSessionTurns, __resetAgentCliState } from "../utils/agentcli_state";

const RECORD = { id: "k1", name: "my_access_key", permissions: { domains: {}, devices: {}, entities: {} } };

beforeEach(() => {
  vi.clearAllMocks();
  mocks.getEntityTree.mockResolvedValue({
    light: { devices: {}, deviceless_entities: ["light.desk"], entity_details: { "light.desk": { entity_id: "light.desk", friendly_name: "Desk", device_id: null, area_id: null, area_name: null, labels: [] } } },
  });
  mocks.getSettings.mockResolvedValue({});
  mocks.createAccessKey.mockResolvedValue({ access_key: "phx_" + "a".repeat(64), ...RECORD });
  mocks.patchAccessKey.mockResolvedValue(RECORD);
  mocks.getAccessKeyConnection.mockResolvedValue({ request_count: 0 });
  mocks.getAccessKeyOAuth.mockResolvedValue({ sign_ins: [] });
  mocks.getAgentCliProviders.mockResolvedValue({ instances: [], provider_types: [] });
});

const stepper = () => screen.getByRole("list", { name: "Setup progress" });
const stepLabels = () => within(stepper()).getAllByRole("listitem").map((li) => li.querySelector(".wizard-step-label")!.textContent);
const current = () => within(stepper()).getAllByRole("listitem").find((li) => li.getAttribute("aria-current") === "step")!.querySelector(".wizard-step-label")!.textContent;
const heading = () => screen.getByRole("heading", { level: 3 }).textContent;
const press = (name: string | RegExp) => fireEvent.click(screen.getByRole("button", { name }));

/** From the choice to the Access step, creating the key on the way. */
async function toAccess(path: "Agent Chat in Home Assistant (Recommended)" | "Connect an External App") {
  press(new RegExp(`^${path.replace(/[.*+?^${}()|[\]\\]/g, "\\$&")}`));
  press("Next");
  press("Create Access Key");
  await waitFor(() => expect(heading()).toBe("Grant Access to One Light"));
}

describe("the setup wizard", () => {
  it("opens on the choice, after Install Phoenix shown as completed", () => {
    render(<OnboardingWizard onCancel={vi.fn()} onFinish={vi.fn()} />);
    expect(heading()).toBe("Choose How to Connect");
    expect(stepLabels()).toEqual(["Install Phoenix", "Choose", "Persona", "Access Key", "Access", "Connect", "Test", "Done"]);
    expect(current()).toBe("Choose");
    const install = within(stepper()).getAllByRole("listitem")[0];
    expect(install).toHaveClass("wizard-step-done");
    expect(within(install).getByText("Completed")).toHaveClass("sr-only");
    // The first step offers Cancel, as the original first step did.
    const onCancel = vi.fn();
    render(<OnboardingWizard onCancel={onCancel} onFinish={vi.fn()} />);
    fireEvent.click(screen.getAllByRole("button", { name: "Cancel" })[1]);
    expect(onCancel).toHaveBeenCalledOnce();
  });

  it("goes back to the step before each one on the external app path", async () => {
    render(<OnboardingWizard onCancel={vi.fn()} onFinish={vi.fn()} />);
    press(/^Connect an External App/);
    expect(heading()).toBe("Choose a Persona");
    expect(current()).toBe("Persona");
    press("Back");
    expect(heading()).toBe("Choose How to Connect");
    expect(screen.getByRole("button", { name: /Connect an External App/ })).toHaveAttribute("aria-pressed", "true");

    press(/^Connect an External App/);
    press("Next");
    expect(heading()).toBe("Name Your Test Access Key");
    press("Back");
    expect(heading()).toBe("Choose a Persona");
    press("Next");
    press("Create Access Key");
    await waitFor(() => expect(heading()).toBe("Grant Access to One Light"));
    expect(mocks.createAccessKey).toHaveBeenCalledOnce();

    press("Back");
    expect(heading()).toBe("Name Your Test Access Key");
    press("Next");
    await waitFor(() => expect(heading()).toBe("Grant Access to One Light"));
    expect(mocks.createAccessKey).toHaveBeenCalledOnce();
    expect(screen.getByRole("button", { name: "Next" })).toBeDisabled();
    press("Grant desk");
    press("Next");
    expect(heading()).toBe("Connect Phoenix MCP to Your AI Agent");
    expect(current()).toBe("Connect");

    press("Back");
    expect(heading()).toBe("Grant Access to One Light");
    press("Next");
    press("Test Connection");
    expect(heading()).toBe("Test the Connection");
    press("Back");
    expect(heading()).toBe("Connect Phoenix MCP to Your AI Agent");
    press("Connect Later");
    expect(heading()).toBe("You're all set");
    expect(current()).toBe("Done");
  });

  it("finishes the Connect step when an app signs in with this key, skipping the test", async () => {
    render(<OnboardingWizard onCancel={vi.fn()} onFinish={vi.fn()} />);
    await toAccess("Connect an External App");
    press("Grant desk");
    press("Next");
    expect(heading()).toBe("Connect Phoenix MCP to Your AI Agent");
    expect(screen.queryByRole("status")).toBeNull();
    // Claude signs in with this key from another tab; the step's poll sees it.
    mocks.getAccessKeyOAuth.mockResolvedValue({ sign_ins: [{ id: "s1", client_name: "Claude" }] });
    await act(async () => { window.dispatchEvent(new CustomEvent("phx-oauth-changed", { detail: "k1" })); });
    await waitFor(() => expect(screen.getByRole("status")).toHaveTextContent("Connected! Claude signed in with this key."));
    expect(screen.queryByRole("button", { name: "Test Connection" })).toBeNull();
    press("Next");
    expect(heading()).toBe("You're all set");
  });

  it("takes the Agent Chat path from Access to the provider, whose Back returns to Access", async () => {
    render(<OnboardingWizard onCancel={vi.fn()} onFinish={vi.fn()} />);
    await toAccess("Agent Chat in Home Assistant (Recommended)");
    expect(stepLabels()).toEqual(["Install Phoenix", "Choose", "Persona", "Access Key", "Access", "Provider", "Try"]);
    press("Grant desk");
    press("Next");
    expect(heading()).toBe("Set Up Your Model Provider");
    expect(current()).toBe("Provider");
    press("Back");
    expect(heading()).toBe("Grant Access to One Light");
  });

  it("shows every button's icon and text, even with the toolbar showing icons only", async () => {
    mocks.getAgentCliProviders.mockResolvedValue({ instances: [{ id: "inst1", name: "My Claude", model: "claude" }], provider_types: [] });
    render(<DisplayModeContext.Provider value="icons"><OnboardingWizard onCancel={vi.fn()} onFinish={vi.fn()} /></DisplayModeContext.Provider>);
    const allLabelled = () => {
      for (const b of document.querySelectorAll<HTMLButtonElement>(".wizard-actions button, .wizard-choice, .agentcli-settings-form-actions button")) {
        expect(b.querySelector("svg"), b.textContent ?? "").not.toBeNull();
        expect(b.textContent?.trim(), b.outerHTML).not.toBe("");
      }
    };
    allLabelled();
    await toAccess("Agent Chat in Home Assistant (Recommended)");
    allLabelled();
    press("Grant desk");
    press("Next");
    await screen.findByRole("button", { name: "Try Now" });
    allLabelled();
  });

  it("opens Agent Chat for the test with an empty conversation", async () => {
    __resetAgentCliState();
    setSessionTurns([{ entries: [{ kind: "user", text: "old", ts: 1 }], messages: [] }]);
    mocks.getAgentCliProviders.mockResolvedValue({ instances: [{ id: "inst1", name: "My Claude", model: "claude" }], provider_types: [] });
    const opened = vi.fn();
    window.addEventListener("phx-open-agentcli", opened);
    try {
      render(<OnboardingWizard onCancel={vi.fn()} onFinish={vi.fn()} />);
      await toAccess("Agent Chat in Home Assistant (Recommended)");
      press("Grant desk");
      press("Next");
      fireEvent.click(await screen.findByRole("button", { name: "Try Now" }));
      expect(opened).toHaveBeenCalledOnce();
      const durable = getDurable();
      expect(durable.freshConversation).toBe(true);
      expect(durable.prefill).toBe("Which lights in my home can you see?");
      expect(durable.instanceId).toBe("inst1");
    } finally {
      window.removeEventListener("phx-open-agentcli", opened);
      __resetAgentCliState();
    }
  });

  it("reports each step with the part its Guide topic explains, and its end", async () => {
    const report = vi.fn<(step: WizardGuideStep | null) => void>();
    const view = render(
      <WizardGuideContext.Provider value={{ report, guideBeside: true }}>
        <OnboardingWizard onCancel={vi.fn()} onFinish={vi.fn()} />
      </WizardGuideContext.Provider>,
    );
    expect(report).toHaveBeenCalledTimes(1);
    const [first] = report.mock.calls[0];
    expect(first?.step).toBe("choose");
    expect(first?.part).toHaveClass("wizard-choice-row");
    expect(first?.content).toHaveClass("wizard-body");
    // The wizard makes room for the Guide beside it.
    expect(document.querySelector(".wizard-root")).toHaveClass("is-guided");

    press(/^Connect an External App/);
    const [second] = report.mock.calls[1];
    expect(second?.step).toBe("persona");
    expect(second?.part.querySelector(".persona-picker, [class*=persona]")).not.toBeNull();

    act(() => view.unmount());
    expect(report).toHaveBeenLastCalledWith(null);
  });
});

describe("the wizard mounted again", () => {
  const inProgress = (progress: WizardProgress) => (
    <WizardProgressContext.Provider value={progress}>
      <OnboardingWizard onCancel={vi.fn()} onFinish={vi.fn()} />
    </WizardProgressContext.Provider>
  );

  it("resumes at the same step with the key it created, as when the panel changes layout", async () => {
    const progress: WizardProgress = new Map();
    const first = render(inProgress(progress));
    await toAccess("Connect an External App");
    press("Grant desk");
    expect(mocks.listAccessKeys).toHaveBeenCalledOnce();
    first.unmount();

    render(inProgress(progress));
    expect(heading()).toBe("Grant Access to One Light");
    expect(current()).toBe("Access");
    // The grant is remembered, and the next step still has the key to show.
    press("Next");
    expect(heading()).toBe("Connect Phoenix MCP to Your AI Agent");
    expect(screen.getByText("Connection instructions")).toBeInTheDocument();
    press("Back");
    press("Back");
    // The key is not created again, and its name is not moved on to a free one.
    expect(screen.getByRole("textbox", { name: /^Name/ })).toHaveValue("my_access_key");
    press("Next");
    await waitFor(() => expect(heading()).toBe("Grant Access to One Light"));
    expect(mocks.createAccessKey).toHaveBeenCalledOnce();
    expect(mocks.listAccessKeys).toHaveBeenCalledOnce();
  });

  it("starts fresh once the shell forgets the run", async () => {
    const progress: WizardProgress = new Map();
    const first = render(inProgress(progress));
    await toAccess("Agent Chat in Home Assistant (Recommended)");
    first.unmount();
    progress.clear();
    render(inProgress(progress));
    expect(heading()).toBe("Choose How to Connect");
    expect(screen.getByRole("button", { name: /^Agent Chat in Home Assistant/ })).toHaveAttribute("aria-pressed", "false");
  });
});

describe("the wizard open in two workspaces", () => {
  it("runs in the workspace on screen and carries on in the other, with fields of its own", async () => {
    const progress: WizardProgress = new Map();
    const report = vi.fn<(step: WizardGuideStep | null) => void>();
    const copies = (front: string) => (
      <WizardProgressContext.Provider value={progress}>
        <WizardGuideContext.Provider value={{ report, guideBeside: true }}>
          {["accessKeys", "my"].map((id) => (
            <WorkspaceVisibleContext.Provider key={id} value={front === id}>
              <section aria-label={id} hidden={front !== id}><OnboardingWizard onCancel={vi.fn()} onFinish={vi.fn()} /></section>
            </WorkspaceVisibleContext.Provider>
          ))}
        </WizardGuideContext.Provider>
      </WizardProgressContext.Provider>
    );
    const view = render(copies("accessKeys"));
    // Only the copy on screen asks the server anything and places the Guide.
    expect(mocks.getSettings).toHaveBeenCalledOnce();
    expect(report).toHaveBeenCalledTimes(1);
    press(/^Connect an External App/);
    press("Next");
    fireEvent.change(screen.getByRole("textbox", { name: /^Name/ }), { target: { value: "hall_agent" } });

    view.rerender(copies("my"));
    const name = screen.getByRole("textbox", { name: /^Name/ });
    expect(name).toHaveValue("hall_agent");
    expect(screen.getByRole("region", { name: "my" })).toContainElement(name);
    expect(document.querySelectorAll(`[id="${name.id}"]`)).toHaveLength(1);
    expect(report.mock.lastCall![0]?.part).toBe(name.closest("[data-guide-part]"));
    press("Create Access Key");
    await waitFor(() => expect(heading()).toBe("Grant Access to One Light"));

    // Back in the first workspace the key is there already, so it can't be created twice.
    view.rerender(copies("accessKeys"));
    expect(heading()).toBe("Grant Access to One Light");
    expect(report.mock.lastCall![0]?.step).toBe("access");
  });

  it("keeps what was typed while its workspace is off screen, and stops asking whether an agent connected", async () => {
    vi.useFakeTimers({ shouldAdvanceTime: true });
    try {
      const progress: WizardProgress = new Map();
      const shown = (onScreen: boolean) => (
        <WizardProgressContext.Provider value={progress}>
          <WorkspaceVisibleContext.Provider value={onScreen}><OnboardingWizard onCancel={vi.fn()} onFinish={vi.fn()} /></WorkspaceVisibleContext.Provider>
        </WizardProgressContext.Provider>
      );
      const view = render(shown(true));
      await toAccess("Connect an External App");
      press("Grant desk");
      press("Next");
      const card = document.querySelector(".wizard-body");
      view.rerender(shown(false));
      mocks.getAccessKeyConnection.mockClear();
      await act(async () => { await vi.advanceTimersByTimeAsync(7_000); });
      expect(mocks.getAccessKeyConnection).not.toHaveBeenCalled();
      view.rerender(shown(true));
      expect(document.querySelector(".wizard-body")).toBe(card);
      await waitFor(() => expect(mocks.getAccessKeyConnection).toHaveBeenCalled());
    } finally {
      vi.useRealTimers();
    }
  });
});
