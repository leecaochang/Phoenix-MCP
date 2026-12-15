// Keep Settings in Settings > Safety: what the card says while the choice is off and on, the typed
// confirmation, the provider switch that is locked while the choice is on, and the link that opens the Guide at the steps for changing editions.
import { act, fireEvent, render, screen, waitFor, within } from "@testing-library/react";
import { beforeEach, describe, expect, it, vi } from "vitest";
import { KeepSettingsCard } from "../components/KeepSettings";
import { OpenGuideContext } from "../shell/openGuide";

const { getKeepSettings, chooseKeepSettings, cancelKeepSettings } = vi.hoisted(() => ({
  getKeepSettings: vi.fn(), chooseKeepSettings: vi.fn(), cancelKeepSettings: vi.fn(),
}));
vi.mock("../api", () => ({ api: { getKeepSettings, chooseKeepSettings, cancelKeepSettings } }));

const OFF = { active: false, providers: null, expires_at: null };
const ON = { active: true, providers: true, expires_at: "2026-12-16T09:30:00+00:00" };
const openGuide = vi.fn();

async function card(state: object = OFF) {
  getKeepSettings.mockResolvedValue(state);
  render(<OpenGuideContext.Provider value={openGuide}><KeepSettingsCard /></OpenGuideContext.Provider>);
  await waitFor(() => expect(getKeepSettings).toHaveBeenCalled());
  await act(async () => {});
}
const button = (name: string, root: HTMLElement = document.body) => within(root).getByRole("button", { name, hidden: true });
const providerSwitch = () => screen.getByRole("checkbox", { name: "Include AI provider API keys", hidden: true });
const ask = () => { fireEvent.click(button("Keep Settings")); return screen.getByRole("dialog"); };

describe("Keep Settings", () => {
  beforeEach(() => { vi.clearAllMocks(); });

  it("needs KEEP typed, keeps provider accounts by default, and then says until when", async () => {
    chooseKeepSettings.mockResolvedValue(ON);
    await card();
    expect(providerSwitch()).toBeChecked();
    expect(providerSwitch()).toBeEnabled();
    const dialog = ask();
    expect(within(dialog).queryByRole("checkbox")).toBeNull();
    expect(dialog).toHaveTextContent("including API keys in plain text, stays on disk and in backups");
    expect(dialog).toHaveTextContent("Requests waiting for approval are cancelled");
    const submit = button("Keep Settings", dialog);
    expect(submit).toBeDisabled();
    fireEvent.change(within(dialog).getByRole("textbox"), { target: { value: "keep" } });
    expect(submit).toBeDisabled();
    fireEvent.change(within(dialog).getByRole("textbox"), { target: { value: "KEEP" } });
    fireEvent.click(submit);
    await waitFor(() => expect(screen.queryByRole("dialog")).toBeNull());
    expect(chooseKeepSettings).toHaveBeenCalledWith(true);
    expect(document.body).toHaveTextContent("Phoenix keeps its settings if you remove it before");
    expect(providerSwitch()).toBeChecked();
    expect(providerSwitch()).toBeDisabled();
  });

  it("sends the cleared provider switch, says the accounts are deleted, and stays open with the error when the choice was not saved", async () => {
    chooseKeepSettings.mockRejectedValueOnce(new Error("The choice could not be saved"));
    await card();
    fireEvent.click(providerSwitch());
    const dialog = ask();
    expect(dialog).toHaveTextContent("Removing Phoenix deletes your AI provider accounts and their API keys.");
    expect(dialog).not.toHaveTextContent("including API keys in plain text");
    fireEvent.change(within(dialog).getByRole("textbox"), { target: { value: "KEEP" } });
    fireEvent.click(button("Keep Settings", dialog));
    await waitFor(() => expect(within(dialog).getByRole("alert")).toHaveTextContent("The choice could not be saved"));
    expect(chooseKeepSettings).toHaveBeenCalledWith(false);
  });

  it("makes way for the Guide page with the steps", async () => {
    await card();
    fireEvent.click(within(ask()).getByRole("link", { name: "How to change editions" }));
    expect(openGuide).toHaveBeenCalledWith("topic.pro", "change-editions");
    expect(screen.queryByRole("dialog")).toBeNull();
    expect(chooseKeepSettings).not.toHaveBeenCalled();
  });

  it("locks the switch until the state is known", async () => {
    getKeepSettings.mockReturnValue(new Promise(() => {}));
    render(<KeepSettingsCard />);
    expect(providerSwitch()).toBeDisabled();
  });

  it("takes the choice back, which unlocks the switch as it was", async () => {
    cancelKeepSettings.mockResolvedValue(OFF);
    await card({ ...ON, providers: false });
    expect(providerSwitch()).not.toBeChecked();
    expect(providerSwitch()).toBeDisabled();
    fireEvent.click(button("Don't Keep Settings"));
    await waitFor(() => expect(button("Keep Settings")).toBeInTheDocument());
    expect(cancelKeepSettings).toHaveBeenCalled();
    expect(providerSwitch()).toBeEnabled();
    expect(providerSwitch()).not.toBeChecked();
  });
});
