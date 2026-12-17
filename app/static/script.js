const tg = window.Telegram?.WebApp;
if (tg) { tg.ready(); tg.expand(); }

const $ = (selector) => document.querySelector(selector);
const searchInput = $("#search-input");
const searchResults = $("#search-results");
const similarResults = $("#similar-results");
const emptyState = $("#empty-state");
const loading = $("#loading");
const toast = $("#toast");
let searchTimer;
let activeController;

function escapeHTML(value) {
  return String(value ?? "").replace(/[&<>"']/g, ch => ({
    "&":"&amp;", "<":"&lt;", ">":"&gt;", '"':"&quot;", "'":"&#39;"
  }[ch]));
}
function showToast(message) {
  toast.textContent = message;
  toast.classList.add("visible");
  setTimeout(() => toast.classList.remove("visible"), 2600);
}
function imageOrFallback(url) {
  return url ? escapeHTML(url) : "https://placehold.co/120x170/211d38/ffffff?text=Anime";
}
function cardHTML(anime, isCenter = false) {
  const score = anime.score && anime.score !== "UNKNOWN" ? `★ ${escapeHTML(anime.score)}` : "Оценка не указана";
  const episodes = anime.episodes && anime.episodes !== "UNKNOWN" ? `${escapeHTML(anime.episodes)} эп.` : "";
  const similarity = Number.isFinite(Number(anime.total_sim)) ? `<span class="similarity">${Math.round(anime.total_sim * 100)}% match</span>` : "";
  return `<article class="anime-card ${isCenter ? "selected-card" : ""}" data-id="${Number(anime.anime_id)}">
    <div class="poster-wrap"><img src="${imageOrFallback(anime.image_url)}" alt="${escapeHTML(anime.name)}" loading="lazy" onerror="this.src='https://placehold.co/120x170/211d38/ffffff?text=Anime'"></div>
    <div class="anime-info"><div class="anime-name">${escapeHTML(anime.name)}</div>
      <div class="anime-meta">${score}${episodes ? ` · ${episodes}` : ""}</div>
      <div class="genre-line">${escapeHTML(anime.genres || "Жанры не указаны")}</div>${similarity}
    </div></article>`;
}
async function runSearch(query) {
  if (query.trim().length < 2) { searchResults.innerHTML = ""; return; }
  if (activeController) activeController.abort();
  activeController = new AbortController();
  searchResults.innerHTML = `<div class="search-message">Ищем тайтлы...</div>`;
  try {
    const response = await fetch(`/api/anime/search?anime_name=${encodeURIComponent(query)}&limit=8`, {signal: activeController.signal});
    if (!response.ok) throw new Error("Ошибка поиска");
    const data = await response.json();
    searchResults.innerHTML = data.found.length
      ? data.found.map(anime => `<button class="search-result" data-id="${anime.anime_id}"><img src="${imageOrFallback(anime.image_url)}" alt=""><span>${escapeHTML(anime.name)}<small>${escapeHTML(anime.genres)}</small></span><b>＋</b></button>`).join("")
      : `<div class="search-message">Ничего не найдено. Попробуй другое название.</div>`;
  } catch (error) {
    if (error.name !== "AbortError") searchResults.innerHTML = `<div class="search-message">Не удалось выполнить поиск. Попробуй ещё раз.</div>`;
  }
}
async function selectAnime(id) {
  searchResults.innerHTML = "";
  searchInput.value = "";
  emptyState.classList.add("hidden");
  loading.classList.remove("hidden");
  similarResults.innerHTML = "";
  $("#universe-title").textContent = "Загружаем вселенную";
  try {
    const [mainResponse, similarResponse] = await Promise.all([
      fetch(`/api/anime/${id}`),
      fetch("/api/anime/similar", {method:"POST", headers:{"Content-Type":"application/json"}, body:JSON.stringify({anime_id:Number(id), limit:18, min_similarity:0.25})})
    ]);
    if (!mainResponse.ok || !similarResponse.ok) throw new Error("Не удалось загрузить подборку");
    const mainAnime = await mainResponse.json();
    const data = await similarResponse.json();
    $("#universe-title").textContent = `Похоже на ${mainAnime.name}`;
    $("#result-count").textContent = `${data.similar.length} тайтлов`;
    similarResults.innerHTML = cardHTML(mainAnime, true) + data.similar.map(anime => cardHTML(anime)).join("");
    if (!data.similar.length) showToast("Пока не нашли достаточно похожих тайтлов.");
    tg?.HapticFeedback?.notificationOccurred("success");
    window.scrollTo({top:document.querySelector(".universe-section").offsetTop - 12, behavior:"smooth"});
  } catch (error) {
    showToast(error.message || "Что-то пошло не так");
    emptyState.classList.remove("hidden");
  } finally { loading.classList.add("hidden"); }
}

searchInput.addEventListener("input", () => {
  clearTimeout(searchTimer);
  searchTimer = setTimeout(() => runSearch(searchInput.value), 280);
});
searchResults.addEventListener("click", event => {
  const button = event.target.closest("[data-id]");
  if (button) selectAnime(button.dataset.id);
});
$("#clear-search").addEventListener("click", () => {
  searchInput.value = ""; searchResults.innerHTML = ""; searchInput.focus();
});
similarResults.addEventListener("click", event => {
  const card = event.target.closest(".anime-card");
  if (card && card.dataset.id) selectAnime(card.dataset.id);
});
