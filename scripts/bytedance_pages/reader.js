"use strict";
(() => {
    const el = id => document.getElementById(id);
    const fields = [el("query"), el("category"), el("city"), el("direction")];
    const pageSize = 16;
    const params = new URLSearchParams(location.search);
    const normalize = value => value.normalize("NFKC").toLowerCase();
    const count = new Intl.NumberFormat("zh-CN");
    const shardLoads = new Map();
    let rows = [], idRows = new Map(), searchIndex = [], matches = [], current = null;
    let desired = params.get("id"), page = 0;
    let dateLabel = "发布日期";

    function fillOptions(select, choices) {
        for (const value of [...new Set(choices)].filter(Boolean).sort((a, b) => a.localeCompare(b, "zh"))) {
            select.add(new Option(value, value));
        }
    }

    function deepUrl(id) {
        const url = new URL(location.href);
        if (id) url.searchParams.set("id", id);
        else url.searchParams.delete("id");
        return url;
    }

    function item(row) {
        const [id, title, category, speciality, direction, cities, date] = row;
        const li = document.createElement("li");
        const anchor = document.createElement("a");
        anchor.href = deepUrl(id);
        anchor.className = "job-card";
        if (id === current) anchor.setAttribute("aria-current", "true");
        const name = document.createElement("strong");
        name.textContent = title;
        const summary = document.createElement("span");
        summary.textContent = [category, speciality, direction, cities.join("、"), date].filter(Boolean).join(" · ");
        anchor.append(name, summary);
        anchor.addEventListener("click", event => {
            if (event.metaKey || event.ctrlKey || event.shiftKey || event.altKey) return;
            event.preventDefault();
            history.pushState(null, "", deepUrl(id));
            showDetails(id, true);
            renderResults();
        });
        li.append(anchor);
        return li;
    }

    function renderResults() {
        const pages = Math.ceil(matches.length / pageSize);
        el("job-list").replaceChildren(...matches.slice(page * pageSize, (page + 1) * pageSize).map(item));
        el("page-label").textContent = pages ? `${page + 1} / ${pages}` : "无匹配";
        el("count").textContent = `${count.format(matches.length)} 条职位`;
        el("previous").disabled = page <= 0;
        el("next").disabled = page + 1 >= pages;
    }

    function search(revealId = null) {
        const tokens = normalize(fields[0].value).trim().split(/\s+/).filter(Boolean);
        const [category, city, direction] = fields.slice(1).map(x => x.value);
        matches = rows.filter((row, i) => (!category || row[2] === category)
            && (!city || row[5].includes(city)) && (!direction || row[4] === direction)
            && tokens.every(token => searchIndex[i].includes(token)));
        const position = revealId ? matches.findIndex(row => row[0] === revealId) : -1;
        page = position < 0 ? 0 : Math.floor(position / pageSize);
        renderResults();
    }

    function shard(part) {
        if (!shardLoads.has(part)) {
            const path = `data/jd-${String(part).padStart(3, "0")}.json`;
            const request = fetch(path).then(r => {
                if (!r.ok) throw new Error("JD 正文暂时无法读取");
                return r.json();
            }).catch(error => {
                shardLoads.delete(part);
                throw error;
            });
            shardLoads.set(part, request);
        }
        return shardLoads.get(part);
    }

    async function showDetails(id, focus = false) {
        current = id;
        const detail = el("detail");
        detail.scrollTop = 0;
        const status = el("detail-status");
        status.classList.remove("error");
        el("detail-body").hidden = true;
        status.hidden = false;
        const row = idRows.get(id);
        if (!row) {
            el("detail-title").textContent = "职位详情";
            status.textContent = id ? "此快照未收录该职位 ID。" : "从列表选择一条职位，或用 ID 搜索。";
            return;
        }
        const [, title, category, speciality, direction, cities, date, part] = row;
        el("detail-title").textContent = title;
        status.textContent = "正在读取完整 JD";
        if (focus && getComputedStyle(detail).overflowY === "visible") {
            detail.scrollIntoView({block: "start", behavior: "smooth"});
        }
        try {
            const jobs = await shard(part);
            if (current !== id) return;
            const record = jobs[id];
            if (!record || record.length !== 5) throw new Error("索引与正文记录不一致");
            const [description, requirements, employment, source, official] = record;
            el("detail-meta").textContent = [category, speciality, employment, (cities.length ? cities.join("、") : "地点未显示"), direction].filter(Boolean).join(" · ");
            const publicId = row[8] ?? id;
            el("detail-origin").textContent = `职位 ID ${publicId} · ${date ? dateLabel + " " + date : dateLabel + "未显示"} · ${source}`;
            el("official").href = official;
            el("permalink").href = deepUrl(id);
            el("description").textContent = description;
            el("requirements").textContent = requirements;
            el("detail-body").hidden = false;
            status.hidden = true;
        } catch (e) {
            if (current !== id) return;
            status.classList.add("error");
            status.textContent = `${e.message}，重新选择该职位可以再试一次。`;
        }
    }

    fetch("data/index.json").then(response => {
        if (!response.ok) throw new Error("职位索引暂时无法读取");
        return response.json();
    }).then(data => {
        rows = data.rows;
        dateLabel = data.dateLabel ?? dateLabel;
        idRows = new Map(rows.map(row => [row[0], row]));
        if (rows.length !== data.count || idRows.size !== data.count) throw new Error("职位索引数量校验失败");
        searchIndex = rows.map(row => normalize([...row.slice(0, 7).flat(), row[8] ?? ""].join(" ")));
        fillOptions(el("category"), rows.map(row => row[2]));
        fillOptions(el("city"), rows.flatMap(row => row[5]));
        fillOptions(el("direction"), rows.map(row => row[4]));
        const direction = params.get("direction");
        if (direction && [...el("direction").options].some(o => o.value === direction)) el("direction").value = direction;
        el("scope-note").textContent = data.scopeNote ?? `快照日期 ${data.snapshot} · 核对 ${data.pages} 页 · 收录 ${count.format(data.count)} 条完整 JD · ${data.offline.length} 条官网已下线职位未收录。`;
        fields.forEach((field, i) => field.addEventListener(i ? "change" : "input", () => search()));
        el("clear").addEventListener("click", () => {
            fields.forEach(field => field.value = "");
            const url = deepUrl(current);
            url.searchParams.delete("direction");
            history.replaceState(null, "", url);
            search();
        });
        el("previous").addEventListener("click", () => { page--; renderResults(); });
        el("next").addEventListener("click", () => { page++; renderResults(); });
        window.addEventListener("popstate", () => {
            const previousId = new URLSearchParams(location.search).get("id");
            showDetails(previousId);
            search(previousId);
        });
        search(desired);
        const initialId = desired ?? matches[0]?.[0];
        if (initialId) showDetails(initialId).then(renderResults);
    }).catch(error => {
        el("count").textContent = error.message;
        el("count").classList.add("error");
    });
})();
