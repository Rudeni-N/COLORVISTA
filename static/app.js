const $ = (id) => document.getElementById(id);
const fileInput = $("fileInput");
const dropzone = $("dropzone");
let analysis = null;
let currentPalette = "dominan";
let currentChart = "histogram";
let previewUrl = null;
let toastTimer;

function toast(message) {
  const el = $("toast");
  el.textContent = message;
  el.classList.add("show");
  clearTimeout(toastTimer);
  toastTimer = setTimeout(() => el.classList.remove("show"), 2200);
}
function rgbText(rgb) { return `rgb(${rgb.join(", ")})`; }
function setError(message) { $("uploadError").textContent = message || ""; }

$("chooseBtn").addEventListener("click", () => fileInput.click());
$("anotherBtn").addEventListener("click", resetToUpload);
fileInput.addEventListener("change", (e) => {
  if (e.target.files && e.target.files[0]) processFile(e.target.files[0]);
  fileInput.value = "";
});
["dragenter","dragover"].forEach(name => dropzone.addEventListener(name, e => {
  e.preventDefault(); e.stopPropagation(); dropzone.classList.add("dragover");
}));
["dragleave","drop"].forEach(name => dropzone.addEventListener(name, e => {
  e.preventDefault(); e.stopPropagation(); dropzone.classList.remove("dragover");
}));
dropzone.addEventListener("drop", e => {
  const file = e.dataTransfer.files && e.dataTransfer.files[0];
  if (file) processFile(file);
});
$("sampleBtn").addEventListener("click", () => {
  // A generated sample image, so the example works without an external asset.
  const c = document.createElement("canvas"); c.width = 640; c.height = 400;
  const ctx = c.getContext("2d");
  const g = ctx.createLinearGradient(0,0,0,400);
  g.addColorStop(0,"#39275f"); g.addColorStop(.43,"#9b548f"); g.addColorStop(.68,"#ffad4e"); g.addColorStop(.72,"#51386f"); g.addColorStop(1,"#201d43");
  ctx.fillStyle = g; ctx.fillRect(0,0,640,400);
  ctx.fillStyle = "#563d70";
  for(let i=0;i<8;i++){ctx.beginPath();ctx.ellipse(i*100-25,55+(i%2)*22,80,18,0,0,Math.PI*2);ctx.fill();}
  ctx.fillStyle="#ffe19b";ctx.beginPath();ctx.arc(490,260,42,Math.PI,Math.PI*2);ctx.fill();
  c.toBlob(blob => processFile(new File([blob],"colorvista-sample.png",{type:"image/png"})),"image/png");
});

async function processFile(file) {
  setError("");
  const allowed = ["image/jpeg","image/png","image/webp"];
  const extOk = /\.(jpe?g|png|webp)$/i.test(file.name);
  if (!allowed.includes(file.type) || !extOk) return setError("Format tidak didukung. Gunakan JPG, PNG, atau WEBP.");
  if (file.size > 5 * 1024 * 1024) return setError("Ukuran gambar terlalu besar. Maksimal 5 MB.");
  let img = new Image();
  const localUrl = URL.createObjectURL(file);
  img.onload = async () => {
    if (img.width < 50 || img.height < 50) {
      URL.revokeObjectURL(localUrl);
      return setError("Resolusi gambar terlalu kecil. Minimum 50 × 50 piksel.");
    }
    $("loading").hidden = false;
    $("chooseBtn").disabled = true;
    $("sampleBtn").disabled = true;
    const form = new FormData(); form.append("image", file);
    try {
      const response = await fetch("/api/analyze", {method:"POST",body:form});
      const data = await response.json();
      if (!response.ok) throw new Error(data.error || "Gambar tidak dapat diproses.");
      analysis = data;
      if (previewUrl) URL.revokeObjectURL(previewUrl);
      previewUrl = localUrl;
      renderResults(file, img);
    } catch (err) {
      URL.revokeObjectURL(localUrl);
      setError(err.message || "Terjadi kesalahan saat menganalisis gambar.");
    } finally {
      $("loading").hidden = true;
      $("chooseBtn").disabled = false;
      $("sampleBtn").disabled = false;
    }
  };
  img.onerror = () => { URL.revokeObjectURL(localUrl); setError("Gambar tidak dapat dibaca."); };
  img.src = localUrl;
}

function resetToUpload() {
  $("results").hidden = true; $("uploadPanel").hidden = false;
  analysis = null; currentPalette = "dominan"; currentChart = "histogram";
  setError("");
  if (previewUrl) URL.revokeObjectURL(previewUrl);
  previewUrl = null;
  window.scrollTo({top:0,behavior:"smooth"});
}
function renderResults(file, img) {
  // Simpan salinan gambar asli dalam ukuran yang ramah untuk dikirim bersama permintaan PDF.
  // Rasio aspek dipertahankan dan resolusi dibatasi agar ukuran payload tetap ringan.
  const maxSide = 1400;
  const scale = Math.min(1, maxSide / Math.max(img.naturalWidth || img.width, img.naturalHeight || img.height));
  const imageCanvas = document.createElement("canvas");
  imageCanvas.width = Math.max(1, Math.round((img.naturalWidth || img.width) * scale));
  imageCanvas.height = Math.max(1, Math.round((img.naturalHeight || img.height) * scale));
  imageCanvas.getContext("2d").drawImage(img, 0, 0, imageCanvas.width, imageCanvas.height);
  analysis.originalImage = imageCanvas.toDataURL("image/jpeg", 0.86);

  $("uploadPanel").hidden = true; $("results").hidden = false;
  $("previewImage").src = previewUrl;
  $("imageMeta").textContent = `Dianalisis pada ${analysis.processedWidth}×${analysis.processedHeight}px · ${analysis.scatter.length.toLocaleString("id-ID")} titik sampel`;
  $("dominantSwatch").style.background = analysis.dominant.hex;
  $("dominantHex").textContent = analysis.dominant.hex;
  $("dominantRgb").textContent = rgbText(analysis.dominant.rgb);
  $("dominantPercent").textContent = `${analysis.dominant.percentage}%`;
  currentPalette = "dominan"; currentChart = "histogram";
  updatePalette(); updateChartTabs(); drawChart();
  window.scrollTo({top:0,behavior:"smooth"});
}
function getPalette() {
  if (currentPalette === "dominan") return analysis.palette.map((p,i)=>({...p,dominant:i===0}));
  return analysis.harmonies[currentPalette].map((p,i)=>({...p,percentage:null,dominant:currentPalette==="komplementer" ? i===0 : i===1}));
}
function updatePalette() {
  const colors = getPalette();
  $("paletteSwatches").innerHTML = colors.map((p,i)=>`
    <div class="palette-item">
      <div class="palette-color" style="background:${p.hex}" title="Klik untuk menyalin ${p.hex}" data-hex="${p.hex}"></div>
      <span class="palette-hex">${p.hex}</span>
      ${p.percentage !== null && p.percentage !== undefined ? `<div class="palette-percent">${p.percentage}%</div>` : ""}
      ${p.dominant ? `<div class="palette-percent">Dominan</div>` : ""}
    </div>`).join("");
  document.querySelectorAll(".palette-tabs .tab").forEach(btn=>{
    const active=btn.dataset.palette===currentPalette;
    btn.classList.toggle("active",active); btn.setAttribute("aria-selected",String(active));
  });
  document.querySelectorAll(".palette-color").forEach(el=>el.addEventListener("click",()=>copyText(el.dataset.hex)));
}
document.querySelectorAll(".palette-tabs .tab").forEach(btn=>btn.addEventListener("click",()=>{
  currentPalette=btn.dataset.palette; updatePalette();
}));
document.querySelectorAll(".copy-btn").forEach(btn=>btn.addEventListener("click",()=>{
  const target=$(btn.dataset.copy);
  copyText(target.textContent);
}));
$("copyAllBtn").addEventListener("click",()=>copyText(getPalette().map(p=>p.hex).join(", ")));
async function copyText(text) {
  try { await navigator.clipboard.writeText(text); toast(`Disalin: ${text}`); }
  catch { toast("Tidak dapat menyalin otomatis pada browser ini."); }
}
document.querySelectorAll(".chart-tabs .tab").forEach(btn=>btn.addEventListener("click",()=>{
  currentChart=btn.dataset.chart; updateChartTabs(); drawChart();
}));
function updateChartTabs() {
  document.querySelectorAll(".chart-tabs .tab").forEach(btn=>{
    const active=btn.dataset.chart===currentChart;
    btn.classList.toggle("active",active); btn.setAttribute("aria-selected",String(active));
  });
  $("histogramLegend").hidden=currentChart!=="histogram";
  $("scatterNote").hidden=currentChart!=="scatter";
  $("helpTitle").textContent=currentChart==="histogram"?"Petunjuk Histogram":"Petunjuk Scatter Plot";
  $("helpText").textContent=currentChart==="histogram"
    ?"Histogram menunjukkan sebaran intensitas (0–255) kanal Red, Green, dan Blue pada seluruh piksel gambar."
    :"Scatter plot menampilkan sampel piksel pada ruang warna RGB. Warna setiap titik mengikuti warna piksel aslinya.";
  $("helpExtra").textContent=currentChart==="histogram"
    ?"Puncak tinggi di sisi kanan berarti kanal tersebut banyak bernilai terang; puncak di kiri berarti dominan gelap."
    :"Tanda silang menunjukkan centroid setiap cluster K-Means. Jumlah titik dibatasi maksimal 2.000 agar visualisasi tetap ringan.";
}
function setupCanvas() {
  const canvas=$("chartCanvas"), rect=canvas.getBoundingClientRect(), dpr=window.devicePixelRatio||1;
  canvas.width=Math.max(1,Math.round(rect.width*dpr)); canvas.height=Math.max(1,Math.round(rect.height*dpr));
  const ctx=canvas.getContext("2d"); ctx.setTransform(dpr,0,0,dpr,0,0);
  return {ctx,w:rect.width,h:rect.height};
}
function drawChart() {
  if (!analysis || $("results").hidden) return;
  const {ctx,w,h}=setupCanvas(); ctx.clearRect(0,0,w,h);
  if(currentChart==="histogram") drawHistogram(ctx,w,h); else drawScatter(ctx,w,h);
}
function drawHistogram(ctx,w,h) {
  const left=38,right=8,top=14,bottom=27,gw=w-left-right,gh=h-top-bottom;
  ctx.font="10px Inter, sans-serif"; ctx.textAlign="right"; ctx.fillStyle="#71809b"; ctx.strokeStyle="#e3e9f1"; ctx.lineWidth=1;
  for(let i=0;i<=4;i++){let y=top+gh*i/4;ctx.beginPath();ctx.moveTo(left,y);ctx.lineTo(w-right,y);ctx.stroke();ctx.fillText(`${100-i*25}%`,left-8,y+3);}
  [0,64,128,192,255].forEach(v=>{let x=left+gw*v/255;ctx.textAlign="center";ctx.fillText(v,x,h-8);});
  const colors=["#e53935","#16a34a","#2563eb"];
  analysis.histogram.forEach((bins,ch)=>{
    const max=Math.max(...bins,1);ctx.beginPath();
    bins.forEach((n,i)=>{let x=left+gw*i/255,y=top+gh-(n/max)*gh*.88;if(i===0)ctx.moveTo(x,y);else ctx.lineTo(x,y);});
    ctx.strokeStyle=colors[ch];ctx.lineWidth=1.8;ctx.stroke();
    ctx.lineTo(left+gw,top+gh);ctx.lineTo(left,top+gh);ctx.closePath();ctx.globalAlpha=.045;ctx.fillStyle=colors[ch];ctx.fill();ctx.globalAlpha=1;
  });
}
function drawScatter(ctx,w,h) {
  const pad=38, gw=w-pad*2, gh=h-pad*2;
  ctx.font="10px Inter, sans-serif";ctx.fillStyle="#71809b";ctx.strokeStyle="#e3e9f1";
  for(let i=0;i<=4;i++){let p=i/4;ctx.beginPath();ctx.moveTo(pad+gw*p,pad);ctx.lineTo(pad+gw*p,pad+gh);ctx.stroke();ctx.beginPath();ctx.moveTo(pad,pad+gh*p);ctx.lineTo(pad+gw,pad+gh*p);ctx.stroke();}
  ctx.fillText("R",w-pad+9,pad+gh+4);ctx.fillText("G",pad-18,pad+gh+15);ctx.fillText("B",pad-18,pad+8);
  analysis.scatter.forEach(pt=>{
    const [r,g,b]=pt.rgb;
    // RGB projected to 2D: horizontal R, vertical G; B is encoded by point brightness.
    const x=pad+(r/255)*gw, y=pad+gh-(g/255)*gh;
    ctx.fillStyle=`rgb(${r},${g},${b})`;ctx.globalAlpha=.7;ctx.beginPath();ctx.arc(x,y,2.5+(b/255)*1.1,0,Math.PI*2);ctx.fill();
  });
  ctx.globalAlpha=1;
  analysis.centroids.forEach(c=>{
    const x=pad+(c[0]/255)*gw,y=pad+gh-(c[1]/255)*gh;
    ctx.strokeStyle="#111827";ctx.lineWidth=1.7;ctx.beginPath();ctx.moveTo(x-6,y);ctx.lineTo(x+6,y);ctx.moveTo(x,y-6);ctx.lineTo(x,y+6);ctx.stroke();
  });
}
$("downloadBtn").addEventListener("click",()=>{
  try {
    const colors=getPalette(), canvas=document.createElement("canvas"), ctx=canvas.getContext("2d");
    const width=900,height=300,pad=42,gap=12,swatchW=(width-pad*2-gap*(colors.length-1))/colors.length;
    canvas.width=width;canvas.height=height;
    ctx.fillStyle="#ffffff";ctx.fillRect(0,0,width,height);
    ctx.fillStyle="#172033";ctx.font="bold 23px Inter, Arial";ctx.fillText("COLORVISTA",pad,42);
    ctx.fillStyle="#71809b";ctx.font="13px Inter, Arial";ctx.fillText(`Color palette · ${currentPalette[0].toUpperCase()+currentPalette.slice(1)}`,pad,64);
    const y=90, swatchH=125;
    colors.forEach((p,i)=>{
      const x=pad+i*(swatchW+gap);ctx.fillStyle=p.hex;ctx.fillRect(x,y,swatchW,swatchH);
      ctx.fillStyle="#172033";ctx.font="bold 15px Inter, Arial";ctx.fillText(p.hex,x,y+swatchH+27);
      if(p.dominant){ctx.fillStyle="#5b6475";ctx.font="12px Inter, Arial";ctx.fillText("DOMINAN",x,y+swatchH+48);}
    });
    ctx.fillStyle="#8a94a6";ctx.font="11px Inter, Arial";ctx.fillText("Generated with COLORVISTA",pad,height-20);
    const link=document.createElement("a");link.download=`colorvista-palette-${currentPalette}.png`;link.href=canvas.toDataURL("image/png");link.click();
    toast("Palette berhasil diunduh.");
  } catch(e) { toast("Palette gagal diunduh, silakan coba lagi."); }
});
window.addEventListener("resize",()=>{if(analysis)drawChart();});




async function downloadPdf() {
  if (!analysis) return;
  const btn = $("downloadPdfBtn");
  const old = btn.innerHTML;
  btn.disabled = true;
  btn.querySelector("strong").textContent = "Membuat PDF...";
  try {
    const response = await fetch("/api/export/pdf", {
      method: "POST",
      headers: {"Content-Type": "application/json"},
      body: JSON.stringify(analysis)
    });
    if (!response.ok) {
      const error = await response.json().catch(() => ({}));
      throw new Error(error.error || "Gagal membuat laporan PDF.");
    }
    const blob = await response.blob();
    const url = URL.createObjectURL(blob);
    const link = document.createElement("a");
    link.href = url;
    link.download = "colorvista-laporan-hasil-analisis.pdf";
    link.click();
    URL.revokeObjectURL(url);
    toast("Laporan PDF berhasil diunduh.");
  } catch (error) {
    toast(error.message || "Gagal mengunduh PDF.");
  } finally {
    btn.disabled = false;
    btn.innerHTML = old;
  }
}
$("downloadPdfBtn").addEventListener("click", downloadPdf);
