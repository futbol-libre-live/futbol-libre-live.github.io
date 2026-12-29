(() => {
  'use strict';

  const OFFICIAL_SOURCES = [
    {
      id: 'fifa-plus',
      slug: '/canales/fifa-plus/',
      name: 'FIFA+ en DAZN',
      region: 'Global',
      description: 'Partidos seleccionados, archivo histórico y resúmenes oficiales. La señal se abre directamente en la plataforma autorizada.',
      officialUrl: 'https://inside.fifa.com/organisation/media-releases/fifa-plus-dazn-global-home-of-football',
      embedUrl: null,
      allowEmbed: false,
      kind: 'Enlace oficial'
    },
    {
      id: 'uefa-tv',
      slug: '/canales/uefa-tv/',
      name: 'UEFA.tv',
      region: 'Global según país',
      description: 'Cobertura oficial de competiciones juveniles, femeninas, resúmenes y archivo UEFA según tu ubicación geográfica.',
      officialUrl: 'https://www.uefa.tv/',
      embedUrl: null,
      allowEmbed: false,
      kind: 'Enlace oficial'
    },
    {
      id: 'espn',
      slug: '/canales/espn/',
      name: 'ESPN México / LATAM',
      region: 'MX / LATAM',
      description: 'Programación, noticias y transmisiones oficiales sujetas a derechos regionales y suscripción de TV de paga o streaming.',
      officialUrl: 'https://www.espn.com.mx/futbol/',
      embedUrl: null,
      allowEmbed: false,
      kind: 'Enlace oficial'
    },
    {
      id: 'tudn',
      slug: '/canales/tudn/',
      name: 'TUDN',
      region: 'MX / EE. UU.',
      description: 'Cobertura de Liga MX, selecciones nacionales y ligas europeas en sus canales y plataformas autorizadas.',
      officialUrl: 'https://www.tudn.com/',
      embedUrl: null,
      allowEmbed: false,
      kind: 'Enlace oficial'
    },
    {
      id: 'fox-sports',
      slug: '/canales/fox-sports-mexico/',
      name: 'FOX Sports México',
      region: 'México',
      description: 'Señales deportivas, horarios y cartelera oficial en México. No permite incrustación en sitios externos.',
      officialUrl: 'https://www.foxsports.com.mx/',
      embedUrl: null,
      allowEmbed: false,
      kind: 'Enlace oficial'
    },
    {
      id: 'dazn',
      slug: '/canales/dazn/',
      name: 'DAZN',
      region: 'Según país',
      description: 'Plataforma de streaming deportivo con derechos específicos según territorio. Abre su sitio para revisar planes y disponibilidad.',
      officialUrl: 'https://www.dazn.com/',
      embedUrl: null,
      allowEmbed: false,
      kind: 'Enlace oficial'
    },
    {
      id: 'claro-sports',
      slug: '/canales/claro-sports/',
      name: 'Claro Sports',
      region: 'LATAM',
      description: 'Noticias, eventos seleccionados y cobertura deportiva oficial en América Latina.',
      officialUrl: 'https://www.clarosports.com/',
      embedUrl: null,
      allowEmbed: false,
      kind: 'Enlace oficial'
    },
    {
      id: 'vix',
      slug: '/canales/vix/',
      name: 'ViX Deportes',
      region: 'MX / LATAM / EE. UU.',
      description: 'Streaming oficial en español con cobertura de fútbol mexicano e internacional según derechos vigentes.',
      officialUrl: 'https://vix.com/',
      embedUrl: null,
      allowEmbed: false,
      kind: 'Enlace oficial'
    }
  ];

  const dom = {
    navToggle: document.getElementById('nav-toggle'),
    mainNav: document.getElementById('main-nav'),
    matchesContainer: document.getElementById('matches'),
    emptyState: document.getElementById('empty'),
    searchInput: document.getElementById('search'),
    competitionSelect: document.getElementById('competition'),
    dayTabs: document.getElementById('day-tabs'),
    resultCount: document.getElementById('result-count'),
    tzLabel: document.getElementById('tz-label'),
    liveClock: document.getElementById('live-clock'),
    totalMatchesStat: document.getElementById('stat-total'),
    verifiedStat: document.getElementById('stat-verified'),
    sourceNote: document.getElementById('schedule-source-note'),
    playerTitle: document.getElementById('player-title'),
    playerViewport: document.getElementById('player-viewport'),
    playerReload: document.getElementById('player-reload'),
    playerClose: document.getElementById('player-close'),
    sourceList: document.getElementById('source-list')
  };

  const state = {
    rawMatches: [],
    matches: [],
    selectedDay: 'all',
    query: '',
    competition: 'all',
    activeSource: OFFICIAL_SOURCES[0],
    embedLoaded: false
  };

  const fmtTime = new Intl.DateTimeFormat('es', { hour: '2-digit', minute: '2-digit', hour12: false });
  const fmtClock = new Intl.DateTimeFormat('es', { hour: '2-digit', minute: '2-digit', hour12: false });
  const fmtShortDate = new Intl.DateTimeFormat('es', { day: 'numeric', month: 'short' });
  const fmtGroupDate = new Intl.DateTimeFormat('es', { weekday: 'long', day: 'numeric', month: 'long', year: 'numeric' });
  const fmtWeekdayShort = new Intl.DateTimeFormat('es', { weekday: 'short', day: 'numeric', month: 'short' });

  function escapeHtml(value) {
    return String(value ?? '').replace(/[&<>"']/g, (ch) => ({
      '&': '&amp;',
      '<': '&lt;',
      '>': '&gt;',
      '"': '&quot;',
      "'": '&#39;'
    })[ch]);
  }

  function safeHttpsUrl(url) {
    if (!url || typeof url !== 'string') return null;
    try {
      const parsed = new URL(url);
      return parsed.protocol === 'https:' ? parsed.href : null;
    } catch {
      return null;
    }
  }

  function localDateKey(date) {
    return [
      date.getFullYear(),
      String(date.getMonth() + 1).padStart(2, '0'),
      String(date.getDate()).padStart(2, '0')
    ].join('-');
  }

  function getRelativeDayTag(dateKey) {
    const now = new Date();
    const todayKey = localDateKey(now);
    const tomorrow = new Date(now.getFullYear(), now.getMonth(), now.getDate() + 1);
    const tomorrowKey = localDateKey(tomorrow);
    if (dateKey === todayKey) return 'Hoy';
    if (dateKey === tomorrowKey) return 'Mañana';
    return null;
  }

  const VERIFIED_STATUS_META = {
    TBD: { label: 'Por confirmar', cls: 'is-done' },
    PST: { label: 'Aplazado', cls: 'is-done' },
    CANC: { label: 'Cancelado', cls: 'is-done' },
    ABD: { label: 'Suspendido', cls: 'is-done' },
    SUSP: { label: 'Suspendido', cls: 'is-done' },
    INT: { label: 'Interrumpido', cls: 'is-live' },
    '1H': { label: 'En juego (1T)', cls: 'is-live' },
    HT: { label: 'Descanso', cls: 'is-live' },
    '2H': { label: 'En juego (2T)', cls: 'is-live' },
    ET: { label: 'Prórroga', cls: 'is-live' },
    BT: { label: 'Descanso prórroga', cls: 'is-live' },
    P: { label: 'Penales', cls: 'is-live' },
    FT: { label: 'Finalizado', cls: 'is-done' },
    AET: { label: 'Finalizado (Prórroga)', cls: 'is-done' },
    PEN: { label: 'Finalizado (Penales)', cls: 'is-done' },
    AWD: { label: 'Resultado oficial', cls: 'is-done' },
    WO: { label: 'Walkover', cls: 'is-done' }
  };

  function getMatchStatus(match) {
    const code = (match.statusCode || '').toUpperCase();
    // Always trust explicit verified provider/admin lifecycle status first
    if (code && code !== 'NS' && VERIFIED_STATUS_META[code]) {
      const meta = VERIFIED_STATUS_META[code];
      const sub = match.elapsed && meta.cls === 'is-live' ? `${match.elapsed}'` : '';
      return { label: match.statusLabel || meta.label, cls: meta.cls, sub };
    }

    const kickoffIso = match.kickoffUtc || match;
    const now = Date.now();
    const start = new Date(kickoffIso).getTime();
    const end = start + 115 * 60 * 1000;
    const diffMs = start - now;

    if (now >= start && now <= end) {
      const elapsed = Math.max(1, Math.floor((now - start) / 60000));
      return { label: 'En horario', cls: 'is-live', sub: `~${Math.min(elapsed, 115)} min` };
    }
    if (now > end) {
      return { label: 'Finalizado', cls: 'is-done', sub: '' };
    }
    if (diffMs > 0 && diffMs <= 24 * 60 * 60 * 1000) {
      const totalMins = Math.max(1, Math.round(diffMs / 60000));
      const h = Math.floor(totalMins / 60);
      const m = totalMins % 60;
      const sub = h > 0 ? `en ${h} h ${m} min` : `en ${m} min`;
      return { label: 'Programado', cls: '', sub };
    }
    return { label: 'Programado', cls: '', sub: '' };
  }

  function formatVerifiedScore(m) {
    if (typeof m.homeScore !== 'number' || typeof m.awayScore !== 'number') return '';
    let extra = '';
    if (typeof m.homePenScore === 'number' && typeof m.awayPenScore === 'number') {
      extra = ` (pen. ${m.homePenScore}-${m.awayPenScore})`;
    } else if (typeof m.homeEtScore === 'number' && typeof m.awayEtScore === 'number') {
      extra = ' (prórroga)';
    }
    return ` ${m.homeScore} – ${m.awayScore}${extra}`;
  }

  function updateClock() {
    if (!dom.liveClock) return;
    const now = new Date();
    dom.liveClock.textContent = `${fmtWeekdayShort.format(now)} · ${fmtClock.format(now)}`;
  }

  function readMatchesFromDom() {
    if (!dom.matchesContainer) return [];
    return [...dom.matchesContainer.querySelectorAll('.match-row')].map((row, idx) => ({
      id: row.dataset.id || `dom-${idx}`,
      kickoffUtc: row.dataset.date,
      competition: row.dataset.competition || 'Fútbol',
      round: row.dataset.round || '',
      home: row.dataset.home || '',
      away: row.dataset.away || '',
      officialUrl: safeHttpsUrl(row.dataset.officialUrl) || 'https://www.premierleague.com/en/matches',
      channelHint: row.dataset.channelHint || 'Consultar operador oficial de tu país',
      embedUrl: null,
      watchUrl: safeHttpsUrl(row.dataset.officialUrl) || 'https://www.premierleague.com/en/matches',
      watchLabel: 'Ficha oficial'
    })).filter((m) => m.kickoffUtc);
  }

  function enrichMatches(rawMatches) {
    return rawMatches
      .map((m) => {
        const d = new Date(m.kickoffUtc);
        if (Number.isNaN(d.getTime())) return null;
        const lKey = localDateKey(d);
        const rel = getRelativeDayTag(lKey);
        const baseGroup = fmtGroupDate.format(d);
        return {
          ...m,
          dateObj: d,
          localKey: lKey,
          localTime: fmtTime.format(d),
          shortDate: fmtShortDate.format(d),
          groupLabel: rel ? `${rel} — ${baseGroup}` : baseGroup,
          tabLabel: rel ? `${rel} · ${fmtShortDate.format(d)}` : fmtWeekdayShort.format(d),
          status: getMatchStatus(m),
          scoreText: formatVerifiedScore(m),
          safePagePath: /^\/partido\/[a-z0-9-]+\/$/.test(m.pagePath || '') ? m.pagePath : null,
          safeOfficialUrl: safeHttpsUrl(m.officialUrl) || '#',
          safeWatchUrl: safeHttpsUrl(m.watchUrl || m.officialUrl) || '#',
          safeEmbedUrl: m.allowEmbed ? safeHttpsUrl(m.embedUrl) : null
        };
      })
      .filter(Boolean)
      .sort((a, b) => a.dateObj - b.dateObj);
  }

  function populateCompetitionFilter() {
    if (!dom.competitionSelect) return;
    const prev = state.competition;
    const comps = [...new Set(state.matches.map((m) => m.competition))].sort((a, b) => a.localeCompare(b, 'es'));
    dom.competitionSelect.innerHTML =
      '<option value="all">Todas las competiciones</option>' +
      comps.map((c) => `<option value="${escapeHtml(c)}">${escapeHtml(c)}</option>`).join('');
    if (comps.includes(prev)) dom.competitionSelect.value = prev;
  }

  function renderDayTabs() {
    if (!dom.dayTabs) return;
    const daysMap = new Map();
    for (const m of state.matches) {
      if (!daysMap.has(m.localKey)) {
        daysMap.set(m.localKey, m.tabLabel);
      }
    }

    const tabs = [{ key: 'all', label: `Todos (${state.matches.length})` }];
    for (const [key, label] of daysMap.entries()) {
      const count = state.matches.filter((m) => m.localKey === key).length;
      tabs.push({ key, label: `${label} (${count})` });
    }

    dom.dayTabs.innerHTML = tabs
      .map(
        (t) =>
          `<button type="button" class="day-tab" data-day="${escapeHtml(t.key)}" aria-pressed="${
            state.selectedDay === t.key
          }">${escapeHtml(t.label)}</button>`
      )
      .join('');

    dom.dayTabs.querySelectorAll('.day-tab').forEach((btn) => {
      btn.addEventListener('click', () => {
        state.selectedDay = btn.dataset.day;
        renderDayTabs();
        renderMatches();
      });
    });
  }

  function getFilteredMatches() {
    const q = state.query.trim().toLocaleLowerCase('es');
    return state.matches.filter((m) => {
      if (state.selectedDay !== 'all' && m.localKey !== state.selectedDay) return false;
      if (state.competition !== 'all' && m.competition !== state.competition) return false;
      if (q) {
        const haystack = `${m.home} ${m.away} ${m.competition} ${m.round} ${m.channelHint} ${m.shortDate} ${m.groupLabel}`.toLocaleLowerCase('es');
        if (!haystack.includes(q)) return false;
      }
      return true;
    });
  }

  function resetFilters() {
    state.selectedDay = 'all';
    state.query = '';
    state.competition = 'all';
    if (dom.searchInput) dom.searchInput.value = '';
    if (dom.competitionSelect) dom.competitionSelect.value = 'all';
    renderDayTabs();
    renderMatches();
  }

  function renderMatches() {
    if (!dom.matchesContainer) return;
    const filtered = getFilteredMatches();

    if (dom.resultCount) {
      dom.resultCount.textContent = `${filtered.length} ${filtered.length === 1 ? 'partido' : 'partidos'}`;
    }

    if (filtered.length === 0) {
      dom.matchesContainer.innerHTML = '';
      if (dom.emptyState) {
        dom.emptyState.hidden = false;
        dom.emptyState.innerHTML =
          'No se encontraron partidos con ese filtro. ' +
          '<button type="button" class="btn btn-outline clear-filters-btn" id="clear-filters-btn">Limpiar filtros</button>';
        const clearBtn = document.getElementById('clear-filters-btn');
        if (clearBtn) clearBtn.addEventListener('click', resetFilters);
      }
      return;
    }

    if (dom.emptyState) dom.emptyState.hidden = true;

    const groups = new Map();
    for (const m of filtered) {
      if (!groups.has(m.localKey)) {
        groups.set(m.localKey, { label: m.groupLabel, items: [] });
      }
      groups.get(m.localKey).items.push(m);
    }

    let html = '';
    for (const group of groups.values()) {
      html += `<div class="date-group-header">${escapeHtml(group.label)}<span>${group.items.length} ${
        group.items.length === 1 ? 'encuentro' : 'encuentros'
      }</span></div>`;
      for (const m of group.items) {
        html += `
          <article class="match-row" data-id="${escapeHtml(m.id)}" data-date="${escapeHtml(m.kickoffUtc)}" data-competition="${escapeHtml(m.competition)}">
            <div class="match-time">
              <time datetime="${escapeHtml(m.kickoffUtc)}">${escapeHtml(m.localTime)}</time>
              <small>${escapeHtml(m.shortDate)}</small>
            </div>
            <div class="match-info">
              <div class="match-meta">
                <span class="comp-tag">${escapeHtml(m.competition)}</span>
                ${m.round ? `<span>· ${escapeHtml(m.round)}</span>` : ''}
              </div>
              <div class="match-teams">${m.safePagePath ? `<a class="match-page-link" href="${escapeHtml(m.safePagePath)}">` : ''}${escapeHtml(m.home)}${m.scoreText ? ` <strong>${escapeHtml(m.scoreText.trim())}</strong> ` : ' — '}${escapeHtml(m.away)}${m.safePagePath ? '</a>' : ''}</div>
              <div class="match-channel-hint">${escapeHtml(m.channelHint)}</div>
            </div>
            <div class="status-col">
              <span class="status-badge ${m.status.cls}">${escapeHtml(m.status.label)}</span>
              ${m.status.sub ? `<span class="countdown-label">${escapeHtml(m.status.sub)}</span>` : ''}
            </div>
            <div class="match-actions">
              <button type="button" class="btn btn-outline match-watch-btn" data-match-id="${escapeHtml(m.id)}"><svg fill="currentColor" width="16" height="16" class="m3-icon m3-icon-sm" viewBox="0 0 24 24" aria-hidden="true"><path d="M12 2C6.48 2 2 6.48 2 12s4.48 10 10 10 10-4.48 10-10S17.52 2 12 2Zm-2 14.5v-9l6 4.5-6 4.5Z"/></svg>Opciones</button>
              <a class="btn" href="${escapeHtml(m.safeOfficialUrl)}" target="_blank" rel="nofollow noopener noreferrer">Oficial <svg fill="currentColor" width="16" height="16" class="m3-icon m3-icon-sm" viewBox="0 0 24 24" aria-hidden="true"><path d="M19 19H5V5h7V3H5c-1.11 0-2 .9-2 2v14c0 1.1.89 2 2 2h14c1.1 0 2-.9 2-2v-7h-2v7ZM14 3v2h3.59l-9.83 9.83 1.41 1.41L19 6.41V10h2V3h-7Z"/></svg></a>
            </div>
          </article>`;
      }
    }

    dom.matchesContainer.innerHTML = html;

    dom.matchesContainer.querySelectorAll('.match-watch-btn').forEach((btn) => {
      btn.addEventListener('click', () => {
        const match = state.matches.find((item) => item.id === btn.dataset.matchId);
        if (!match) return;
        selectSource({
          id: `match-${match.id}`,
          slug: null,
          name: `${match.home} — ${match.away}`,
          region: `${match.competition}${match.round ? ' · ' + match.round : ''}`,
          description: `${match.channelHint}. Horario local: ${match.localTime} (${match.shortDate}).`,
          officialUrl: match.safeWatchUrl,
          embedUrl: match.safeEmbedUrl,
          allowEmbed: Boolean(match.safeEmbedUrl),
          kind: match.safeEmbedUrl ? 'Reproductor autorizado' : 'Ficha oficial'
        });
        document.getElementById('reproductor')?.scrollIntoView({ behavior: 'smooth', block: 'start' });
      });
    });
  }

  function renderSourceList() {
    if (!dom.sourceList) return;
    dom.sourceList.innerHTML = OFFICIAL_SOURCES.map((src) => {
      const active = state.activeSource && state.activeSource.id === src.id;
      return `
        <button type="button" class="source-option" data-source-id="${escapeHtml(src.id)}" aria-pressed="${active}">
          <span>
            <strong>${escapeHtml(src.name)}</strong>
            <small>${escapeHtml(src.region)}</small>
          </span>
          <span class="source-kind">${src.allowEmbed ? 'Embed' : 'Oficial'}</span>
        </button>`;
    }).join('');

    dom.sourceList.querySelectorAll('.source-option').forEach((btn) => {
      btn.addEventListener('click', () => {
        const found = OFFICIAL_SOURCES.find((s) => s.id === btn.dataset.sourceId);
        if (found) selectSource(found);
      });
    });
  }

  function renderPlayer() {
    if (!dom.playerViewport || !dom.playerTitle) return;
    const src = state.activeSource || OFFICIAL_SOURCES[0];
    dom.playerTitle.textContent = src.name;
    const canEmbed = Boolean(src.allowEmbed && safeHttpsUrl(src.embedUrl));

    if (dom.playerReload) dom.playerReload.disabled = !state.embedLoaded;
    if (dom.playerClose) dom.playerClose.disabled = !state.embedLoaded;

    if (state.embedLoaded && canEmbed) {
      dom.playerViewport.innerHTML = `<iframe src="${escapeHtml(
        safeHttpsUrl(src.embedUrl)
      )}" title="${escapeHtml(src.name)}" loading="lazy" allowfullscreen sandbox="allow-scripts allow-same-origin allow-presentation" allow="autoplay; encrypted-media; picture-in-picture" referrerpolicy="strict-origin-when-cross-origin"></iframe>`;
      return;
    }

    const safeLink = safeHttpsUrl(src.officialUrl) || '#';
    const guideBtn = src.slug
      ? `<a class="btn btn-outline" href="${escapeHtml(src.slug)}">Ver guía del canal</a> `
      : '';

    dom.playerViewport.innerHTML = `
      <div class="player-placeholder">
        <span class="ph-badge">${escapeHtml(src.region || 'Plataforma oficial')}</span>
        <h3>${escapeHtml(src.name)}</h3>
        <p>${escapeHtml(src.description)}</p>
        ${
          canEmbed
            ? `<button type="button" class="btn" id="load-embed-btn">Cargar reproductor autorizado</button> `
            : ''
        }
        ${guideBtn}<a class="btn${canEmbed ? ' btn-outline' : ''}" href="${escapeHtml(
      safeLink
    )}" target="_blank" rel="nofollow noopener noreferrer">Abrir en sitio oficial <svg fill="currentColor" width="16" height="16" class="m3-icon m3-icon-sm" viewBox="0 0 24 24" aria-hidden="true"><path d="M19 19H5V5h7V3H5c-1.11 0-2 .9-2 2v14c0 1.1.89 2 2 2h14c1.1 0 2-.9 2-2v-7h-2v7ZM14 3v2h3.59l-9.83 9.83 1.41 1.41L19 6.41V10h2V3h-7Z"/></svg></a>
      </div>`;

    const loadBtn = document.getElementById('load-embed-btn');
    if (loadBtn) {
      loadBtn.addEventListener('click', () => {
        state.embedLoaded = true;
        renderPlayer();
      });
    }
  }

  function selectSource(source) {
    state.activeSource = source;
    state.embedLoaded = false;
    renderSourceList();
    renderPlayer();
  }

  function bindChannelCardButtons() {
    document.querySelectorAll('[data-preview-channel]').forEach((btn) => {
      btn.addEventListener('click', () => {
        const found = OFFICIAL_SOURCES.find((s) => s.id === btn.dataset.previewChannel);
        if (!found) return;
        selectSource(found);
        document.getElementById('reproductor')?.scrollIntoView({ behavior: 'smooth', block: 'start' });
      });
    });
  }

  function bindControls() {
    if (dom.navToggle && dom.mainNav) {
      dom.navToggle.addEventListener('click', () => {
        const open = dom.mainNav.classList.toggle('is-open');
        dom.navToggle.setAttribute('aria-expanded', String(open));
      });
      dom.mainNav.querySelectorAll('a').forEach((link) => {
        link.addEventListener('click', () => {
          dom.mainNav.classList.remove('is-open');
          dom.navToggle.setAttribute('aria-expanded', 'false');
        });
      });
    }

    if (dom.searchInput) {
      dom.searchInput.addEventListener('input', () => {
        state.query = dom.searchInput.value;
        renderMatches();
      });
    }

    if (dom.competitionSelect) {
      dom.competitionSelect.addEventListener('change', () => {
        state.competition = dom.competitionSelect.value;
        renderMatches();
      });
    }

    if (dom.playerReload) {
      dom.playerReload.addEventListener('click', () => {
        if (!state.embedLoaded) return;
        const iframe = dom.playerViewport?.querySelector('iframe');
        if (iframe) iframe.src = iframe.src;
      });
    }

    if (dom.playerClose) {
      dom.playerClose.addEventListener('click', () => {
        state.embedLoaded = false;
        renderPlayer();
      });
    }
  }

  function refreshStatuses() {
    updateClock();
    if (state.rawMatches.length === 0) return;
    state.matches = enrichMatches(state.rawMatches);
    renderDayTabs();
    renderMatches();
  }

  async function initSchedule() {
    state.rawMatches = readMatchesFromDom();
    state.matches = enrichMatches(state.rawMatches);
    updateClock();

    try {
      const tz = Intl.DateTimeFormat().resolvedOptions().timeZone;
      if (dom.tzLabel && tz) {
        dom.tzLabel.textContent = tz.replaceAll('_', ' ');
      }
    } catch {
      // Keep default label
    }

    try {
      const res = await fetch('./data/matches.json', { cache: 'no-cache' });
      if (res.ok) {
        const payload = await res.json();
        if (Array.isArray(payload.matches) && payload.matches.length > 0) {
          state.rawMatches = payload.matches;
          state.matches = enrichMatches(state.rawMatches);
        }
        if (payload.verifiedDateLabel && dom.verifiedStat) {
          dom.verifiedStat.textContent = payload.verifiedDateLabel;
        }
        if (payload.notes && dom.sourceNote) {
          dom.sourceNote.innerHTML =
            `Actualizado el ${escapeHtml(payload.verifiedDateLabel || '27 dic. 2026')} · ${escapeHtml(payload.notes)} ` +
            `<a href="${escapeHtml(safeHttpsUrl(payload.sourceUrl) || 'https://www.premierleague.com/en/matches')}" target="_blank" rel="nofollow noopener noreferrer">${escapeHtml(payload.sourceName || 'Fuente oficial')}</a>.`;
        }
      }
    } catch {
      // Graceful fallback to pre-rendered DOM schedule
    }

    if (dom.totalMatchesStat) {
      dom.totalMatchesStat.textContent = `${state.matches.length} partidos`;
    }

    populateCompetitionFilter();
    renderDayTabs();
    renderMatches();

    // Keep live clock, countdowns, and match statuses fresh automatically
    setInterval(refreshStatuses, 30000);
  }

  bindControls();
  bindChannelCardButtons();
  renderSourceList();
  renderPlayer();
  initSchedule();
})();
