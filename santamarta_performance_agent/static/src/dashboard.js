/** @odoo-module **/

import { Component, onMounted, onWillStart, onWillUnmount, useEffect, useRef, useState } from "@odoo/owl";
import { loadBundle } from "@web/core/assets";
import { _t } from "@web/core/l10n/translation";
import { deserializeDateTime, formatDateTime, serializeDateTime } from "@web/core/l10n/dates";
import { registry } from "@web/core/registry";
import { useService } from "@web/core/utils/hooks";

const { DateTime } = luxon;
const number = new Intl.NumberFormat(undefined, { maximumFractionDigits: 2 });
const categories = {
    sales: _t("Sales"),
    inventory: _t("Inventory"),
    accounting: _t("Accounting"),
    contacts: _t("Contacts"),
    other: _t("Other"),
};

class PerformanceDashboard extends Component {
    static template = "santamarta_performance_agent.Dashboard";
    static props = ["*"];

    setup() {
        this.orm = useService("orm");
        this.state = useState({ hours: 6, rows: [], loading: true, error: false, resource: "cpu" });
        const responseCanvas = useRef("responseChart");
        const resourceCanvas = useRef("resourceChart");
        onWillStart(() => loadBundle("web.chartjs_lib"));
        useEffect(() => {
            const charts = [];
            if (responseCanvas.el) charts.push(new Chart(responseCanvas.el, this.chartConfig("response")));
            if (resourceCanvas.el) charts.push(new Chart(resourceCanvas.el, this.chartConfig(this.state.resource)));
            return () => charts.forEach((chart) => chart.destroy());
        }, () => [responseCanvas.el, resourceCanvas.el, this.state.rows, this.state.resource]);
        this.loadSequence = 0;
        onWillStart(() => this.load());
        onMounted(() => {
            this.timer = setInterval(() => this.load(), 60_000);
        });
        onWillUnmount(() => {
            clearInterval(this.timer);
            this.loadSequence++;
        });
    }

    async load() {
        const sequence = ++this.loadSequence;
        this.state.loading = true;
        try {
            const since = serializeDateTime(DateTime.now().minus({ hours: this.state.hours }));
            const rows = await this.orm.searchRead(
                "santamarta.performance.snapshot",
                [["collected_at", ">=", since]],
                ["collected_at", "metrics"],
                { limit: 288, order: "collected_at desc, id desc" }
            );
            if (sequence === this.loadSequence) {
                this.state.rows = rows.reverse();
                this.state.error = false;
            }
        } catch {
            if (sequence === this.loadSequence) {
                this.state.error = true;
            }
        } finally {
            if (sequence === this.loadSequence) {
                this.state.loading = false;
            }
        }
    }

    setRange(event) {
        this.state.hours = Number(event.target.value);
        this.load();
    }

    get latest() {
        return this.state.rows.at(-1);
    }

    get cards() {
        const metrics = this.latest.metrics;
        return [
            [_t("Response time p95"), metrics.response_p95_ms, " ms", _t("Sampled requests"), "fa-line-chart", "blue"],
            [_t("Observed users"), metrics.observed_users_1h, "", _t("Device logs · last hour"), "fa-users", "purple"],
            [_t("Host CPU"), metrics.cpu_percent, "%", _t("Average between captures"), "fa-tachometer", "teal"],
            [_t("Memory usage"), metrics.memory_percent, "%", _t("Latest capture"), "fa-server", "orange"],
        ];
    }

    get resources() {
        const metrics = this.latest.metrics;
        return [
            [_t("CPU"), metrics.cpu_percent, "blue"],
            [_t("Memory"), metrics.memory_percent, "teal"],
            [_t("Disk"), metrics.disk_percent, "orange"],
        ];
    }

    metricKey(series) {
        return { cpu: "cpu_percent", memory: "memory_percent", response: "response_p95_ms" }[series];
    }

    hasSeries(series) {
        return this.state.rows.some((row) => Number.isFinite(row.metrics[this.metricKey(series)]));
    }

    chartConfig(series) {
        const key = this.metricKey(series);
        const unit = series === "response" ? " ms" : "%";
        const data = [];
        for (const row of this.state.rows) {
            const x = deserializeDateTime(row.collected_at).toMillis();
            const previous = data.at(-1);
            if (previous && x - previous.x > 8 * 60_000) {
                data.push({ x: (previous.x + x) / 2, y: null });
            }
            data.push({ x, y: Number.isFinite(row.metrics[key]) ? row.metrics[key] : null });
        }
        const color = series === "memory" ? "#28a59e" : "#5969e2";
        const dark = document.documentElement.dataset.bsTheme === "dark"
            || getComputedStyle(document.body).colorScheme === "dark";
        const axis = dark ? "#c0c9d6" : "#526078";
        const grid = dark ? "#ffffff20" : "#22395718";
        return {
            type: "line",
            data: {
                datasets: [{
                    data, borderColor: color, backgroundColor: color, borderWidth: 2,
                    pointRadius: data.length > 40 ? 0 : 3, pointHoverRadius: 5,
                    pointHitRadius: 10, spanGaps: false,
                }],
            },
            options: {
                animation: false,
                responsive: true,
                maintainAspectRatio: false,
                interaction: { intersect: false, mode: "nearest", axis: "x" },
                scales: {
                    x: {
                        type: "time", grid: { display: false },
                        ticks: { color: axis, maxTicksLimit: 5, maxRotation: 0 },
                    },
                    y: {
                        beginAtZero: true,
                        max: series === "memory" ? 100 : undefined,
                        suggestedMax: series === "cpu" ? 1 : undefined,
                        grid: { color: grid },
                        ticks: { color: axis, maxTicksLimit: 5, callback: (v) => this.format(v, unit) },
                    },
                },
                plugins: {
                    legend: { display: false },
                    tooltip: { callbacks: { label: (context) => this.format(context.parsed.y, unit) } },
                },
            },
        };
    }

    get diagnostics() {
        const m = this.latest.metrics;
        const checks = [
            [DateTime.now().diff(deserializeDateTime(this.latest.collected_at), "minutes").minutes > 15,
                _t("The latest capture is over 15 minutes old. Check Odoo’s scheduled jobs.")],
            [m.cpu_percent >= 90, _t("Average host CPU was at least 90% between the latest captures.")],
            [m.memory_percent >= 90, _t("Host memory usage is at least 90%.")],
            [m.disk_percent >= 90, _t("Disk usage is at least 90%.")],
            [m.cron_failed > 0, _t("Scheduled jobs have reported failures.")],
            [m.cron_overdue > 0, _t("Some scheduled jobs are past their expected execution time.")],
            [m.odoo_processes === 0, _t("The agent could not see any Odoo processes.")],
            [m.db_lock_waits > 0, _t("A visible PostgreSQL connection is waiting for a lock.")],
            [m.response_count_5m >= 20 && m.response_p95_ms >= 2000,
                _t("Sampled server processing p95 is at least two seconds.")],
        ];
        return checks.filter(([triggered]) => triggered).map(([, message]) => message);
    }

    get applications() {
        const rows = Object.entries(this.latest.metrics.response_by_app || {})
            .map(([key, data]) => ({ key, label: categories[key] || key, ...data }))
            .sort((a, b) => b.p95_ms - a.p95_ms);
        const max = Math.max(1, ...rows.map((row) => row.p95_ms || 0));
        return rows.map((row) => ({ ...row, width: (row.p95_ms || 0) / max * 100 }));
    }

    get operationalMetrics() {
        const metrics = this.latest.metrics;
        return [
            [_t("Observed sessions · last hour"), metrics.observed_sessions_1h, ""],
            [_t("Visible Odoo processes"), metrics.odoo_processes, ""],
            [_t("Disk usage"), metrics.disk_percent, "%"],
            [_t("Database connections"), metrics.db_connections, ""],
            [_t("Database lock waits"), metrics.db_lock_waits, ""],
            [_t("Scheduled jobs with failures"), metrics.cron_failed, ""],
            [_t("Overdue scheduled jobs"), metrics.cron_overdue, ""],
            [_t("Installed modules"), metrics.installed_modules, ""],
        ];
    }

    format(value, unit = "") {
        return Number.isFinite(value) ? number.format(value) + unit : "—";
    }

    date(value) {
        return formatDateTime(deserializeDateTime(value));
    }
}

registry.category("actions").add("santamarta_performance_dashboard", PerformanceDashboard);
