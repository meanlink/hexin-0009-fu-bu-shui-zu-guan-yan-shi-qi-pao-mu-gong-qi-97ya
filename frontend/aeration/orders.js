import { esc } from "../ui.js";
import { asStationTime, day, hour, localInput } from "./clock.js";
import { dispatchNames } from "./labels.js";

function hoursFields(order) {
  return `<label>开阀时间（中国标准时间）<input name="starts" type="datetime-local" step="3600"
      value="${order?.starts ? esc(localInput(order.starts)) : ""}" required></label>
    <label>连续时长（小时）<input name="duration_hours" type="number" min="1" max="3"
      value="${order?.duration_hours ?? 1}" required></label>
    <label>加留流量（L/min）<input name="reserve_lpm" type="number" min="0" max="100"
      value="${order?.reserve_lpm ?? 0}" required></label>`;
}

export function newOrder(circuits, start) {
  return `<form data-draft class="air-form">
    <label>档号<input name="code" placeholder="SHIFT-26" maxlength="20" required></label>
    <label>节目或演示名称<input name="title" maxlength="100" required></label>
    <label>供气回路<select name="circuit_code">${circuits.map(circuit =>
      `<option value="${esc(circuit.code)}">${esc(circuit.code)} · ${esc(circuit.name)}</option>`).join("")}</select></label>
    ${hoursFields({starts: start})}<button>保存草稿</button>
  </form>`;
}

export function swapPanel(published) {
  if (published.length < 2) return "";
  const options = published.map(order =>
    `<option value="${esc(order.code)}">${esc(order.code)} · ${day(order.starts)} ${hour(order.starts)}</option>`).join("");
  return `<details class="swap-panel"><summary>对调两场已签演出的开场时间</summary>
    <form data-swap class="air-form">
      <label>第一场<select name="first">${options}</select></label>
      <label>第二场<select name="second">${options}</select></label>
      <button>对调开场时间</button>
      <p class="swap-hint">两场同时核算通过才一起换档；任一不满足则照原令演出。重试不会重复出令。</p>
    </form></details>`;
}

export function orderCard(order, writable, signer) {
  const draft = order.state === "draft";
  return `<article class="shift-order">
    <header><span>${esc(order.code)} · ${dispatchNames[order.state]}</span><h3>${esc(order.title)}</h3>
      <p>${esc(order.circuit_code)} ｜ ${day(order.starts)} ${hour(order.starts)} ｜ ${order.duration_hours} 小时
      ｜ 合计 ${order.demand_lpm + order.reserve_lpm} L/min</p>
      ${order.replaces_code ? `<p class="swap-lineage">本令替下 ${esc(order.replaces_code)}</p>` : ""}</header>
    ${draft && writable ? `<details><summary>调整档期或保留量</summary><form class="air-form" data-adjust="${esc(order.code)}">
      ${hoursFields(order)}<button>保存调整</button></form></details>` : ""}
    ${order.state === "published" && writable ? `<details><summary>登记演后实测用气</summary>
      <form class="air-form" data-usage="${esc(order.code)}">
        <label>实测用气（L/min）<input name="measured_lpm" type="number" min="1" max="700" required></label>
        <button>登记实测</button></form></details>` : ""}
    ${draft && signer ? `<button data-publish="${esc(order.code)}">发布开阀令</button>` : ""}
    ${order.state === "published" && signer ? `<button data-cancel="${esc(order.code)}">撤销并退回余量</button>` : ""}
    ${draft ? "" : `<a data-card="${esc(order.code)}" href="/#opening">查看班前卡</a>`}
  </article>`;
}

export function toRequest(values) {
  return {...values, starts: asStationTime(values.starts)};
}
