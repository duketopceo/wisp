import QtQuick
import QtTest
import "../harness"
import "../../../apps/wisp-gui/pages"

Item {
  id: root
  width: 960
  height: 720

  FixtureService { id: svc }
  Settings { id: page; service: svc; anchors.fill: parent }

  TestCase {
    name: "gui_settings_budget"
    when: windowShown

    function loadCaps(daily, monthly) {
      svc.load({ status: "idle",
        spend: { cap_usd: daily, monthly_cap_usd: monthly } }, {})
      page.syncDrafts()
    }

    function init() {
      page.drafts = ({}); page.base = ({}); page.budgetPending = ({})
      page.keyPending = ({}); svc.configSetCalls = []
      page.budgetError = ""; page.budgetNotice = ""
      svc.configSetManyCalls = []; svc.configSetManyImpl = null
      loadCaps(8, 10)
    }

    function test_trimmed_save_acknowledges_draft() {
      page.editDraft("budget.daily_usd", " 5 ")
      verify(page.budgetDirty)
      page.saveBudget()
      compare(svc.configSetManyCalls.length, 1)
      compare(svc.configSetManyCalls[0]["budget.daily_usd"], "5")
      compare(page.draftValue("budget.daily_usd"), "5")
      verify(!page.budgetDirty)
      compare(page.budgetNotice, page.tr("ui.budget.notice.saved"))
    }

    function test_stale_cap_refresh_does_not_revert_daily_on_monthly_save() {
      compare(page.draftValue("budget.daily_usd"), "8")
      loadCaps(2, 10)
      compare(page.draftValue("budget.daily_usd"), "2")
      verify(!page.budgetDirty)
      page.editDraft("budget.monthly_usd", "20")
      verify(page.budgetDirty)
      page.saveBudget()
      compare(svc.configSetManyCalls.length, 1)
      verify(svc.configSetManyCalls[0]["budget.daily_usd"] === undefined)
      compare(svc.configSetManyCalls[0]["budget.monthly_usd"], "20")
    }

    function test_cap_refresh_preserves_edited_draft() {
      page.editDraft("budget.daily_usd", "5")
      loadCaps(2, 10)
      compare(page.draftValue("budget.daily_usd"), "5")
      verify(page.budgetDirty)
      page.editDraft("budget.monthly_usd", "20")
      page.saveBudget()
      compare(svc.configSetManyCalls.length, 1)
      compare(svc.configSetManyCalls[0]["budget.daily_usd"], "5")
      compare(svc.configSetManyCalls[0]["budget.monthly_usd"], "20")
    }

    function test_single_key_save_preserves_other_and_later_edits() {
      svc.config = ({ "agent.model": "old", "agent.other": "keep" })
      svc.configValues = svc.config
      page.syncDrafts()
      page.editDraft("agent.model", "new")
      page.editDraft("agent.other", "edited")
      page.save("agent.model")
      compare(svc.configSetCalls.length, 1)
      compare(svc.configSetCalls[0].key, "agent.model")
      compare(svc.configSetCalls[0].value, "new")
      svc.config = ({ "agent.model": "new", "agent.other": "keep" })
      svc.configValues = svc.config
      svc.configSaved = "agent.model"
      svc.configUpdated()
      verify(!page.edited("agent.model"))
      compare(page.draftValue("agent.other"), "edited")
      verify(page.edited("agent.other"))
      page.editDraft("agent.model", "newer")
      svc.configUpdated()
      compare(page.draftValue("agent.model"), "newer")
      verify(page.edited("agent.model"))
    }

    function test_pending_save_does_not_clobber_newer_edit() {
      page.editDraft("budget.daily_usd", "5")
      var held = null
      svc.configSetManyImpl = function (patch, callback) {
        held = { patch: patch, callback: callback }
      }
      page.saveBudget()
      verify(held !== null)
      page.editDraft("budget.daily_usd", "6")
      svc.config = ({ "budget.daily_usd": "5", "budget.monthly_usd": "10" })
      svc.configValues = svc.config
      svc.configSaved = "budget"
      svc.configUpdated()
      held.callback(true)
      compare(page.draftValue("budget.daily_usd"), "6")
      verify(page.budgetDirty)
      compare(page.base["budget.daily_usd"], "5")
    }
  }
}
