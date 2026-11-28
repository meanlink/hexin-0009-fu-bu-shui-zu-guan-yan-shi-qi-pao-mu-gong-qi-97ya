import { can, table } from "../ui.js";
import { airApi } from "./api.js";
import { basisNames } from "./labels.js";
import { attempt, formValues, head, note, notice, valve } from "./layout.js";

const circuitForm = `<form data-circuit-form class="air-form">
  <label>回路编号<input name="code" placeholder="B11" maxlength="20" required></label>
  <label>演示点位<input name="name" maxlength="100" required></label>
  <label>阀柜标识<input name="cabinet" maxlength="60" required></label>
  <label>标定流量（L/min）<input name="demand_lpm" type="number" min="10" max="350" required></label>
  <label>停阀复位（小时）<input name="rest_hours" type="number" min="0" max="2" value="1" required></label>
  <button>登记回路</button>
</form>`;

export async function circuits(root) {
  const [catalogue, usage] = await Promise.all([airApi.circuits(), airApi.usage()]);
  root.classList.add("air-work");
  root.innerHTML = head("潮窗水族科普站", "供气回路", "每组气泡幕有独立阀柜和标定流量，共用平台气源。")
    + `<div class="air-split"><section>
      <h2>共用总管下游</h2><div class="circuit-manifold">${catalogue.map(valve).join("") ||
      '<p class="empty">登记第一个阀柜后，再安排现场演示。</p>'}</div>
      <h2>演后实测估值</h2>
      ${table(["回路", "实测场次", "估值依据", "当前估值"], usage.map(row =>
        [`${row.circuit_code} · ${row.name}`, row.samples < 5 ? `${row.samples} 场（不足 5 场）` : `${row.samples} 场`,
         basisNames[row.basis], `${row.estimate_lpm} L/min`]))}
      </section><aside class="air-pane">
      <h2>站点标定</h2><p>相同阀柜两次演示之间要留出停阀复位。开启时加上对应档期的班中保留量。
      换档核算按回路实测九成分位估值，不足五场实测时沿用标定值。</p>
      ${can("operator", "admin") ? circuitForm : ""}
      ${notice}</aside></div>`;
  const form = root.querySelector("[data-circuit-form]");
  if (form) form.onsubmit = attempt(root, form.querySelector("button"), async () => {
    const circuit = await airApi.addCircuit(formValues(form));
    await circuits(root);
    note(root, "已登记 " + circuit.code);
  });
}
