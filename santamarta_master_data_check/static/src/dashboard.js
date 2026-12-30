/** @odoo-module **/
import { Component, onWillStart, useState } from "@odoo/owl";
import { onMounted, useRef } from "@odoo/owl";
import { user } from "@web/core/user";
import { useSetupAction } from "@web/search/action_hook";
import { registry } from "@web/core/registry";
import { useService } from "@web/core/utils/hooks";

export class MasterDataCheck extends Component {
    static template = "santamarta_master_data_check.Dashboard";
    static props = ["*"];
    setup() {
        this.orm = useService("orm");
        this.action = useService("action");
        this.rootRef = useRef("dashboardRoot");
        this.view = this.props.action?.tag === "santamarta_master_data_check_findings" ? "findings" : "dashboard";
        const context = this.props.action?.context || {};
        const candidate = this.props.state?.mdcView || this.props.globalState?.mdcView || {};
        const saved = candidate.userId === user.userId && candidate.view === this.view ? candidate : {};
        const category=saved.filter || context.mdc_filter;
        const status=saved.status || context.mdc_status;
        const findingType=saved.findingType || context.mdc_finding_type;
        this.state = useState({ report: null, loading: true, running: false, error: "",
            filter: ["all","warning","notice","info"].includes(category) ? category : "all",
            status: ["all","open","reviewed","dismissed"].includes(status) ? status : "all",
            findingType: typeof findingType === "string" ? findingType : "all",
            query: typeof saved.query === "string" ? saved.query : "" });
        useSetupAction({
            getLocalState: () => ({mdcView:this.captureView()}),
            getGlobalState: () => ({mdcView:this.captureView()}),
        });
        onWillStart(() => this.load(saved.scanId || context.mdc_scan_id || this.props.action?.params?.scan_id));
        onMounted(() => {
            this.restoreView(saved);
            requestAnimationFrame(() => this.restoreView(saved));
        });
    }
    rootEl() { return this.rootRef.el; }
    captureView() {
        const root = this.rootEl();
        const row = this.returnRecord && root && [...root.querySelectorAll('[data-mdc-row]')]
            .find(el => el.dataset.mdcRow === this.returnRecord);
        return {userId:user.userId,view:this.view,status:this.state.status,findingType:this.state.findingType,scanId:this.scan?.id || false,filter:this.state.filter,query:this.state.query,
            top:root?.scrollTop || 0,left:root?.scrollLeft || 0,
            anchor:row ? {key:this.returnRecord,offset:row.getBoundingClientRect().top-root.getBoundingClientRect().top} : null};
    }
    restoreView(saved) {
        const root=this.rootEl();
        if (!root || !this.scan || this.scan.id !== saved.scanId) return;
        root.scrollTop=Number.isFinite(saved.top) ? Math.max(0,saved.top) : 0;
        root.scrollLeft=Number.isFinite(saved.left) ? Math.max(0,saved.left) : 0;
        if (saved.anchor && Number.isFinite(saved.anchor.offset)) {
            const row=[...root.querySelectorAll('[data-mdc-row]')].find(el=>el.dataset.mdcRow === saved.anchor.key);
            if (row) root.scrollTop += row.getBoundingClientRect().top-root.getBoundingClientRect().top-saved.anchor.offset;
        }
    }
    async load(id = false) {
        this.state.loading = true;
        this.state.error = "";
        try {
            this.state.report = await this.orm.call("sm.mdc.scan", "dashboard", [id || false]);
            if (!this.findingTypeOptions.some(option => option.key === this.state.findingType)) this.state.findingType = "all";
        }
        catch { this.state.error = "The diagnosis could not be loaded. Check your Analyst role and selected companies, then retry."; }
        finally { this.state.loading = false; }
    }
    async run() {
        if (this.state.running) return;
        this.state.running = true;
        this.state.error = "";
        try {
            const id = await this.orm.call("sm.mdc.scan", "run_default", []);
            this.state.status = "all";
            await this.load(id);
        } catch { this.state.error = "The diagnosis could not be completed. Check your product/contact read permissions and company scope. Source records were not modified."; }
        finally { this.state.running = false; }
    }
    get isFindings() { return this.view === "findings"; }
    showFindings(filter = "all", status = "all", findingType = "all") {
        return this.action.doAction("santamarta_master_data_check.action_findings", {additionalContext:{
            mdc_scan_id:this.scan?.id || false,mdc_filter:filter,mdc_status:status,mdc_finding_type:findingType}});
    }
    showDashboard() {
        return this.action.doAction("santamarta_master_data_check.action_dashboard", {additionalContext:{
            mdc_scan_id:this.scan?.id || false}});
    }
    get statusOptions() {
        const findings=this.state.report?.findings || [];
        return [{key:"all",label:"All statuses",count:findings.length},
            ...[{key:"open",label:"Open"},{key:"reviewed",label:"Reviewed"},{key:"dismissed",label:"Dismissed"}]
                .map(item=>({...item,count:findings.filter(f=>f.status===item.key).length}))];
    }
    get findingTypeOptions() {
        const findings=this.state.report?.findings || [];
        const types=new Map();
        for (const finding of findings) {
            if (!types.has(finding.code)) types.set(finding.code,{key:finding.code,label:finding.title,count:0});
            types.get(finding.code).count++;
        }
        return [{key:"all",label:"All finding types",count:findings.length},
            ...[...types.values()].sort((a,b)=>a.label.localeCompare(b.label))];
    }
    configure() {
        return this.action.doAction({type: "ir.actions.act_window", name: "Configure diagnosis", res_model: "sm.mdc.scan", views: [[false,"form"]], target: "current"});
    }
    history() {
        return this.action.doAction({type: "ir.actions.act_window", name: "Diagnoses and settings", res_model: "sm.mdc.scan", views: [[false,"list"],[false,"form"]]});
    }
    async exportReport() {
        const result = await this.orm.call("sm.mdc.scan", "export_csv", [[this.scan.id]]);
        const url = URL.createObjectURL(new Blob(["\ufeff", result.content], {type: "text/csv;charset=utf-8"}));
        const link = document.createElement("a"); link.href=url; link.download=result.filename; link.click();
        setTimeout(() => URL.revokeObjectURL(url), 1000);
    }
    async openRecords(finding, recordId = false) {
        const action = await this.orm.call("sm.mdc.finding", "action_open_records", [[finding.id], recordId]);
        this.returnRecord = recordId ? `${finding.id}:${recordId}` : null;
        return this.action.doAction(action);
    }
    async mark(finding, status) {
        await this.orm.write("sm.mdc.finding", [finding.id], {status});
        finding.status = status;
    }
    get scan() { return this.state.report?.scan || false; }
    get summary() { return this.scan?.summary || {}; }
    get findings() {
        const q = this.state.query.toLocaleLowerCase();
        return (this.state.report?.findings || []).filter(f =>
            (this.state.filter === "all" || f.severity === this.state.filter) &&
            (this.state.status === "all" || f.status === this.state.status) &&
            (this.state.findingType === "all" || f.code === this.state.findingType) &&
            (!q || [f.title,f.reason,f.code,...f.records.flatMap(r=>[r.name,r.company,r.owner,...(r.values||[]).map(v=>v.value)])].join(" ").toLocaleLowerCase().includes(q)));
    }
    get findingGroups() {
        const groups = new Map();
        for (const finding of this.findings) {
            if (!groups.has(finding.code)) groups.set(finding.code, {
                code:finding.code,title:finding.title,severity:finding.severity,
                reason:finding.reason,recommendation:finding.recommendation,sets:[],count:0,separateMatches:false,
            });
            const group=groups.get(finding.code);
            group.count++;
            const firstValue=finding.records[0]?.values?.[0];
            group.sets.push({id:finding.id,number:group.sets.length+1,count:finding.count,
                label:firstValue && !firstValue.missing ? `${firstValue.label}: ${firstValue.value}` : "",
                rows:finding.records.map(record=>({key:`${finding.id}:${record.id}`,record,finding}))});
            group.separateMatches ||= finding.count > 1;
        }
        return [...groups.values()];
    }
    get cards() {
        const s=this.summary;
        return [{label:"Records checked", value:s.records||0, detail:`${s.products||0} product variants · ${s.contacts||0} contacts`, icon:"fa-database", color:"blue"},
            {label:"Records with findings", value:s.affected||0, detail:"Unique records with review findings or data gaps",icon:"fa-search",color:"purple"},
            {label:"Review findings",value:s.warning||0,detail:"Identifier, format and relationship checks",icon:"fa-exclamation-triangle",color:"amber"},
            {label:"Cross-company comparisons",value:s.info||0,detail:"Possible local differences · not duplicates",icon:"fa-building-o",color:"teal"}];
    }
    get categories() {
        return [{key:"warning",label:"Review",value:this.summary.warning||0,color:"#d68a27"},
            {key:"notice",label:"Data gaps",value:this.summary.notice||0,color:"#6975de"},
            {key:"info",label:"Comparisons",value:this.summary.info||0,color:"#219d91"}];
    }
    get ringStyle() {
        const total=this.summary.total_findings||0;
        if (!total) return "background:conic-gradient(#e9edf4 0deg 360deg)";
        const a=(this.summary.warning||0)/total*360;
        const b=a+(this.summary.notice||0)/total*360;
        return `background:conic-gradient(#d68a27 0deg ${a}deg,#6975de ${a}deg ${b}deg,#219d91 ${b}deg 360deg)`;
    }
    get rules() {
        return Object.entries(this.summary.rules||{}).map(([code,count])=>({code,count,
            label:(this.state.report.findings.find(f=>f.code===code)?.title||code)})).sort((a,b)=>b.count-a.count).slice(0,5);
    }
    bar(count) { return `width:${Math.max(3, count/Math.max(1,...this.rules.map(r=>r.count))*100)}%`; }
    date(value) {
        if (!value) return "";
        return new Intl.DateTimeFormat(undefined,{dateStyle:"medium",timeStyle:"short"}).format(new Date(value.replace(" ","T")+"Z"));
    }
    get trendPoints() {
        const rows=this.state.report?.history||[];
        const max=Math.max(1,...rows.map(r=>r.count));
        return rows.map((r,i)=>`${rows.length===1?150:20+i/(rows.length-1)*260},${90-r.count/max*65}`).join(" ");
    }
}
registry.category("actions").add("santamarta_master_data_check",MasterDataCheck);

registry.category("actions").add("santamarta_master_data_check_findings",MasterDataCheck);
