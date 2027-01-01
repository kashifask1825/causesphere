function showRoleFields() {
  const chosen = document.querySelector("input[name=role]:checked");
  document.querySelectorAll("fieldset[data-role]").forEach(function (group) {
    group.hidden = group.disabled = !chosen || group.dataset.role !== chosen.value;
  });
}
document.querySelectorAll("input[name=role]").forEach(function (radio) {
  radio.addEventListener("change", showRoleFields);
});
showRoleFields();
const show = document.getElementById("show-password");
if (show) {
  show.addEventListener("change", function () {
    document.querySelector("input[name=password]").type = show.checked ? "text" : "password";
  });
}
