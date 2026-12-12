// Illustrate the recorded shop comparison and the two retail snapshots.
// Only the scenario and selected recording change. No SQL runs on this page.
"use strict";
const byId = id => document.getElementById(id);
const explanations = {
  shop: [
    "Removing the filter adds a refund of 90. A better refund count keeps both scores at 3/5.",
    "The filter now excludes the refund. Paid orders total 20 + 30, and the candidate matches 4 of 5 answers."
  ],
  retail: [
    "One order has two lines for tea. The join counts its 500¢ shipping fee twice, inflating the total by 50%.",
    "One line per order hides the bug. The same join gives the right total here, but fails on the split order."
  ]
};
let current = "shop";
const alternative = {shop: false, retail: false};
function show(name) {
  current = name;
  const shipping = name === "retail";
  const match = alternative[name];
  for (const id of ["shop", "retail"]) byId(id).setAttribute("aria-pressed", String(id === name));
  byId("demo").classList.toggle("pass", match);
  byId("shopSQL").hidden = shipping;
  byId("shippingSQL").hidden = !shipping;
  byId("question").textContent = shipping
    ? "How much shipping did we collect on orders with tea?"
    : "How much revenue came from paid orders?";
  byId("baseline").textContent = shipping ? "1,000¢" : "50";
  byId("candidate").textContent = shipping ? (match ? "1,000¢" : "1,500¢") : (match ? "50" : "140");
  byId("status").textContent = match ? "Match" : "Regression";
  byId("score").textContent = "Matches " + (shipping
    ? (match ? "1/1 → 1/1" : "1/1 → 0/1")
    : (match ? "3/5 → 4/5" : "3/5 → 3/5"));
  byId("queryTitle").textContent = shipping ? (match ? "Single line" : "Split lines") : "Candidate diff";
  byId("filter").textContent = (match ? "+" : "−") + " WHERE status = 'paid'";
  byId("explain").textContent = explanations[name][Number(match)];
  byId("switch").querySelector("span").textContent = shipping
    ? (match ? "Split a line" : "Combine lines")
    : (match ? "Remove filter" : "Restore filter");
  byId("detail").href = shipping ? "./retail.html" : "./studio.html";
  byId("detail").firstChild.textContent = shipping
    ? "See snapshots " : (match ? "See original run " : "See all tasks ");
  byId("announcement").textContent = [
    byId("question").textContent, byId("status").textContent,
    "Baseline " + byId("baseline").textContent, "Candidate " + byId("candidate").textContent,
    byId("explain").textContent
  ].join(". ");
}
for (const id of ["shop", "retail"]) byId(id).addEventListener("click", () => show(id));
byId("switch").addEventListener("click", () => {
  alternative[current] = !alternative[current];
  show(current);
});
