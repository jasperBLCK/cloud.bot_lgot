// Apply the saved theme before first paint, even if the API is offline.
const displayPrefs = (() => {
  const values = {theme:"light",size:"normal",reduce:false};
  const media = matchMedia("(prefers-color-scheme:dark)");
  const motion = matchMedia("(prefers-reduced-motion:reduce)");
  try {
    const saved=JSON.parse(localStorage.getItem("sfera.display") || "{}");
    if (["auto","light","dark"].includes(saved.theme)) values.theme=saved.theme;
    if (["large","xl"].includes(saved.size)) values.size=saved.size;
    values.reduce=saved.reduce===true;
  } catch {}
  function apply() {
    const root=document.documentElement;
    const dark=values.theme==="auto"?media.matches:values.theme==="dark";
    root.dataset.theme=dark?"dark":"light";
    root.dataset.size=values.size;
    root.dataset.motion=motion.matches || values.reduce?"reduce":"full";
    document.querySelector('meta[name="theme-color"]').content=dark?"#10151b":"#f4f5ef";
    document.querySelectorAll('[data-pref] button').forEach(button=>{
      button.setAttribute('aria-pressed',String(values[button.parentElement.dataset.pref]===button.value));
    });
    const checkbox=document.getElementById("motion-check");
    if(checkbox) {
      checkbox.checked=root.dataset.motion==="reduce";
      checkbox.disabled=motion.matches;
    }
    window.dispatchEvent(new Event('displaychange'));
  }
  media.addEventListener('change',apply);
  motion.addEventListener('change',apply);
  apply();
  return {apply,set(key,value){
    values[key]=value;
    try{localStorage.setItem("sfera.display", JSON.stringify(values))}catch{}
    apply();
  }};
})();
