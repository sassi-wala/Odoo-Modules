/** @odoo-module **/

import { Component, onWillStart, onWillUnmount, proxy, useProps } from "@odoo/owl";
import { registry } from "@web/core/registry";
import { useService } from "@web/core/utils/hooks";

// Couleur de chaque groupe d'invités (numéro 0 à 11). -1 = invité sans groupe.
const PALETTE = [
    "#e76f51", "#2a9d8f", "#e9c46a", "#577590", "#9b5de5", "#f15bb5",
    "#00b4d8", "#90be6d", "#f4a261", "#6d6875", "#bc6c25", "#43aa8b",
];
const NO_GROUP_COLOR = "#adb5bd";
const CHAIR_SIZE = 0.34; // mètres
const CHAIR_OFFSET = 0.22; // distance entre le bord de la table et le centre de la chaise
const ROW_SPACING = 0.55;

// Éléments que l'utilisateur peut ajouter sur le plan.
export const ELEMENT_OPTIONS = [
    { value: "round", label: "Table ronde" },
    { value: "rect", label: "Table rectangulaire" },
    { value: "row", label: "Rangée de chaises" },
    { value: "zone", label: "Zone debout" },
    { value: "stage", label: "Scène" },
    { value: "dance", label: "Piste de danse" },
    { value: "buffet", label: "Buffet" },
    { value: "bar", label: "Bar" },
    { value: "door", label: "Porte / entrée" },
    { value: "screen", label: "Écran" },
    { value: "custom", label: "Autre élément" },
];
export const ROOM_SHAPES = [
    { value: "rect", label: "Rectangle" },
    { value: "L", label: "En L" },
    { value: "U", label: "En U" },
    { value: "T", label: "En T" },
];
export const GROUP_MODES = [
    { value: "together", label: "Garder les groupes ensemble" },
    { value: "mix", label: "Mélanger les groupes" },
    { value: "free", label: "Remplir dans l'ordre" },
];

export function groupColor(color) {
    if (color === undefined || color === null || color < 0) {
        return NO_GROUP_COLOR;
    }
    return PALETTE[color % PALETTE.length];
}

export class EventDesignerPlan extends Component {
    static template = "event_designer.Plan";
    // Owl 3 : les props se déclarent avec useProps (sans schéma = tout est accepté).
    props = useProps();

    setup() {
        this.orm = useService("orm");
        this.notification = useService("notification");
        this.actionService = useService("action");
        const action = (this.props && this.props.action) || {};
        const params = action.params || {};
        const context = action.context || {};
        this.eventId = params.event_id || context.active_id;
        this.elementOptions = ELEMENT_OPTIONS;
        this.roomShapes = ROOM_SHAPES;
        this.groupModes = GROUP_MODES;
        this.state = proxy({
            loading: true,
            data: null,
            selectedId: null,
            selectedGuestId: null,
            dragOverId: null,
            newSeats: 8,
        });
        this.drag = null;
        this.draggedGuestId = null;

        onWillStart(async () => {
            await this.load();
        });
        onWillUnmount(() => this.stopDragListeners());
    }

    // ------------------------------------------------------------------
    // Chargement et appels serveur
    // ------------------------------------------------------------------
    async load() {
        const data = await this.orm.call("eventd.event", "get_plan_data", [[this.eventId]]);
        this.state.data = data;
        this.state.loading = false;
        if (this.state.selectedId && !data.tables.some((t) => t.id === this.state.selectedId)) {
            this.state.selectedId = null;
        }
    }

    errorMessage(error) {
        return (
            (error && error.data && error.data.message) ||
            (error && error.message) ||
            String(error)
        );
    }

    async run(callback) {
        try {
            return await callback();
        } catch (error) {
            this.notification.add(this.errorMessage(error), { type: "danger" });
        } finally {
            await this.load();
        }
    }

    // ------------------------------------------------------------------
    // Calculs d'affichage
    // ------------------------------------------------------------------
    get room() {
        return this.state.data.room;
    }

    get rules() {
        return this.state.data.event.rules;
    }

    get scale() {
        return Math.max(14, Math.min(60, Math.floor(860 / this.room.width)));
    }

    get tables() {
        return this.state.data.tables;
    }

    get selectedTable() {
        return this.tables.find((t) => t.id === this.state.selectedId) || null;
    }

    get currentType() {
        const id = this.state.data.event.type_id;
        return this.state.data.types.find((t) => t.id === id) || null;
    }

    get canApplyLayout() {
        const type = this.currentType;
        return Boolean(type && type.layout && type.layout !== "none");
    }

    get roomStyle() {
        const s = this.scale;
        return `width:${this.room.width * s}px;height:${this.room.length * s}px;`;
    }

    blockStyle(block) {
        const s = this.scale;
        return `left:${block.x * s}px;top:${block.y * s}px;width:${block.w * s}px;height:${block.l * s}px;`;
    }

    tableStyle(table) {
        const s = this.scale;
        const left = (table.x - table.w / 2) * s;
        const top = (table.y - table.h / 2) * s;
        return `left:${left}px;top:${top}px;width:${table.w * s}px;height:${table.h * s}px;`;
    }

    bodyStyle(table) {
        const s = this.scale;
        const left = ((table.w - table.body_w) / 2) * s;
        const top = ((table.h - table.body_h) / 2) * s;
        return `left:${left}px;top:${top}px;width:${table.body_w * s}px;height:${table.body_h * s}px;`;
    }

    tableClass(table) {
        return {
            "evd-table": true,
            "evd-seating": table.is_seating,
            "evd-decor": !table.is_seating,
            [`evd-shape-${table.shape}`]: true,
            "evd-selected": this.state.selectedId === table.id,
            "evd-dragover": this.state.dragOverId === table.id,
            "evd-full": table.state === "full",
            "evd-over": table.state === "over",
        };
    }

    /**
     * Position (en pixels, dans l'emprise de l'élément) de chaque chaise.
     * On calcule dans le sens « non pivoté », puis on échange x et y si l'élément est pivoté.
     */
    chairs(table) {
        if (!table.is_seating || table.shape === "zone") {
            return [];
        }
        const s = this.scale;
        const size = CHAIR_SIZE * s;
        const rotated = table.rotated;
        const w0 = rotated ? table.h : table.w;
        const h0 = rotated ? table.w : table.h;
        const bw0 = rotated ? table.body_h : table.body_w;
        const bh0 = rotated ? table.body_w : table.body_h;
        const guests = table.guests;
        const result = [];
        const place = (cx, cy, index) => {
            const x = rotated ? cy : cx;
            const y = rotated ? cx : cy;
            const guest = guests[index];
            result.push({
                style:
                    `left:${x * s - size / 2}px;top:${y * s - size / 2}px;width:${size}px;height:${size}px;` +
                    (guest ? `background:${groupColor(guest.color)};` : ""),
                filled: Boolean(guest),
                title: guest ? guest.name : "",
            });
        };
        if (table.shape === "round") {
            const cx = w0 / 2;
            const cy = h0 / 2;
            const radius = bw0 / 2 + CHAIR_OFFSET;
            for (let i = 0; i < table.seats; i++) {
                const angle = (2 * Math.PI * i) / table.seats - Math.PI / 2;
                place(cx + radius * Math.cos(angle), cy + radius * Math.sin(angle), i);
            }
        } else if (table.shape === "row") {
            const left0 = (w0 - bw0) / 2;
            for (let i = 0; i < table.seats; i++) {
                place(left0 + (i + 0.5) * ROW_SPACING, h0 / 2, i);
            }
        } else {
            const top = Math.ceil(table.seats / 2);
            const bottom = table.seats - top;
            const left0 = (w0 - bw0) / 2;
            const topY = (h0 - bh0) / 2 - CHAIR_OFFSET;
            const bottomY = (h0 + bh0) / 2 + CHAIR_OFFSET;
            let index = 0;
            for (let i = 0; i < top; i++) {
                place(left0 + ((i + 0.5) * bw0) / top, topY, index++);
            }
            for (let i = 0; i < bottom; i++) {
                place(left0 + ((i + 0.5) * bw0) / bottom, bottomY, index++);
            }
        }
        return result;
    }

    guestStyle(guest) {
        return `border-left:6px solid ${groupColor(guest.color)};`;
    }

    legendStyle(group) {
        return `background:${groupColor(group.color)};`;
    }

    get occupancyStyle() {
        return `width:${Math.min(this.state.data.stats.occupancy, 100)}%;`;
    }

    alertClass(alert) {
        return `alert alert-${alert.level} py-1 px-2 mb-1`;
    }

    // ------------------------------------------------------------------
    // Déplacement des éléments (souris / doigt)
    // ------------------------------------------------------------------
    onTablePointerDown(ev, table) {
        if (ev.button !== undefined && ev.button !== 0) {
            return;
        }
        ev.preventDefault();
        this.state.selectedId = table.id;
        this.drag = {
            id: table.id,
            startX: ev.clientX,
            startY: ev.clientY,
            origX: table.x,
            origY: table.y,
            moved: false,
        };
        window.addEventListener("pointermove", this.onPointerMove);
        window.addEventListener("pointerup", this.onPointerUp);
    }

    onPointerMove = (ev) => {
        const drag = this.drag;
        if (!drag) {
            return;
        }
        const table = this.tables.find((t) => t.id === drag.id);
        if (!table) {
            return;
        }
        const dx = (ev.clientX - drag.startX) / this.scale;
        const dy = (ev.clientY - drag.startY) / this.scale;
        if (!drag.moved && Math.abs(dx) + Math.abs(dy) < 0.05) {
            return;
        }
        drag.moved = true;
        const snap = (value) => Math.round(value * 10) / 10;
        const minX = table.w / 2;
        const maxX = this.room.width - table.w / 2;
        const minY = table.h / 2;
        const maxY = this.room.length - table.h / 2;
        table.x = Math.min(Math.max(snap(drag.origX + dx), minX), Math.max(maxX, minX));
        table.y = Math.min(Math.max(snap(drag.origY + dy), minY), Math.max(maxY, minY));
    };

    onPointerUp = async () => {
        const drag = this.drag;
        this.stopDragListeners();
        if (!drag) {
            return;
        }
        const table = this.tables.find((t) => t.id === drag.id);
        if (!table) {
            return;
        }
        if (drag.moved) {
            await this.run(() =>
                this.orm.write("eventd.table", [table.id], { pos_x: table.x, pos_y: table.y })
            );
        } else if (this.state.selectedGuestId && table.is_seating) {
            const guestId = this.state.selectedGuestId;
            this.state.selectedGuestId = null;
            await this.assignGuest(guestId, table.id);
        }
    };

    stopDragListeners() {
        this.drag = null;
        window.removeEventListener("pointermove", this.onPointerMove);
        window.removeEventListener("pointerup", this.onPointerUp);
    }

    // ------------------------------------------------------------------
    // Invités : glisser-déposer ou clic
    // ------------------------------------------------------------------
    onGuestDragStart(ev, guest) {
        this.draggedGuestId = guest.id;
        if (ev.dataTransfer) {
            ev.dataTransfer.setData("text/plain", String(guest.id));
            ev.dataTransfer.effectAllowed = "move";
        }
    }

    onTableDragOver(ev, table) {
        if (!table.is_seating) {
            return;
        }
        ev.preventDefault();
        this.state.dragOverId = table.id;
    }

    onTableDragLeave() {
        this.state.dragOverId = null;
    }

    async onTableDrop(ev, table) {
        ev.preventDefault();
        this.state.dragOverId = null;
        const guestId = this.draggedGuestId;
        this.draggedGuestId = null;
        if (guestId && table.is_seating) {
            await this.assignGuest(guestId, table.id);
        }
    }

    onGuestClick(guest) {
        this.state.selectedGuestId = this.state.selectedGuestId === guest.id ? null : guest.id;
    }

    async assignGuest(guestId, tableId) {
        await this.run(() => this.orm.write("eventd.guest", [guestId], { table_id: tableId }));
    }

    async unseatGuest(guest) {
        await this.run(() => this.orm.write("eventd.guest", [guest.id], { table_id: false }));
    }

    // ------------------------------------------------------------------
    // Éléments : ajout, réglages
    // ------------------------------------------------------------------
    async onAddElement(ev) {
        const shape = ev.target.value;
        ev.target.value = "";
        if (shape) {
            await this.addTable(shape);
        }
    }

    async addTable(shape) {
        const seats = { round: this.state.newSeats, rect: this.state.newSeats, row: 10, zone: 50 }[shape] || 0;
        await this.run(async () => {
            const id = await this.orm.call(
                "eventd.event",
                "plan_add_table",
                [[this.eventId], shape, seats]
            );
            this.state.selectedId = id;
        });
    }

    async deleteSelected() {
        const table = this.selectedTable;
        if (!table) {
            return;
        }
        await this.run(async () => {
            await this.orm.unlink("eventd.table", [table.id]);
            this.state.selectedId = null;
            if (table.guests.length) {
                this.notification.add(
                    `${table.guests.length} invité(s) de ${table.name} sont à replacer.`,
                    { type: "warning" }
                );
            }
        });
    }

    async writeSelected(values) {
        const table = this.selectedTable;
        if (table) {
            await this.run(() => this.orm.write("eventd.table", [table.id], values));
        }
    }

    async changeSeats(delta) {
        const table = this.selectedTable;
        if (table) {
            const step = table.shape === "zone" ? 10 * delta : delta;
            await this.writeSelected({ seats: table.seats + step });
        }
    }

    async renameSelected(ev) {
        const name = ev.target.value.trim();
        if (name) {
            await this.writeSelected({ name });
        }
    }

    async toggleRotate() {
        const table = this.selectedTable;
        if (table) {
            await this.writeSelected({ rotated: !table.rotated });
        }
    }

    async changeSize(axis, delta) {
        const table = this.selectedTable;
        if (!table) {
            return;
        }
        const field = axis === "w" ? "size_w" : "size_l";
        const current = axis === "w" ? table.base_w : table.base_l;
        const value = Math.max(0.5, Math.round((current + delta) * 10) / 10);
        await this.writeSelected({ [field]: value });
    }

    // ------------------------------------------------------------------
    // Règles, type d'événement et salle
    // ------------------------------------------------------------------
    async setEventField(field, value) {
        let result = value;
        if (field === "rule_priority_group_id" || field === "type_id") {
            result = value ? parseInt(value, 10) : false;
        } else if (field === "fill_limit") {
            const number = parseInt(value, 10);
            result = Math.max(10, Math.min(Number.isNaN(number) ? 100 : number, 100));
        }
        await this.run(() => this.orm.write("eventd.event", [this.eventId], { [field]: result }));
    }

    async applyLayout() {
        if (!this.canApplyLayout) {
            return;
        }
        const message =
            "Remplacer tous les éléments du plan par la disposition de départ de ce type ? " +
            "Les invités seront retirés de leurs tables.";
        if (!window.confirm(message)) {
            return;
        }
        await this.run(async () => {
            const result = await this.orm.call("eventd.event", "apply_layout", [[this.eventId]]);
            this.state.selectedId = null;
            if (result && result.skipped) {
                this.notification.add(
                    `${result.skipped} table(s) n'ont pas pu être placées : la salle est trop petite.`,
                    { type: "warning" }
                );
            } else {
                this.notification.add("Disposition appliquée.", { type: "success" });
            }
        });
    }

    async setRoomSize(field, ev) {
        const value = parseFloat(ev.target.value);
        if (!Number.isNaN(value)) {
            await this.run(() => this.orm.write("eventd.room", [this.room.id], { [field]: value }));
        }
    }

    async setRoomShape(ev) {
        const kind = ev.target.value;
        await this.run(() => this.orm.call("eventd.room", "apply_shape", [[this.room.id], kind]));
    }

    // ------------------------------------------------------------------
    // Barre d'outils
    // ------------------------------------------------------------------
    async autoAssign() {
        await this.run(async () => {
            const result = await this.orm.call("eventd.event", "auto_assign", [[this.eventId]]);
            if (result.unplaced) {
                this.notification.add(
                    `${result.placed} invité(s) placés, ${result.unplaced} sans place : ajoutez des tables.`,
                    { type: "warning" }
                );
            } else {
                this.notification.add(`${result.placed} invité(s) placés automatiquement.`, {
                    type: "success",
                });
            }
        });
    }

    async clearAll() {
        await this.run(() =>
            this.orm.call("eventd.event", "action_clear_assignments", [[this.eventId]])
        );
    }

    openForm() {
        this.actionService.doAction({
            type: "ir.actions.act_window",
            res_model: "eventd.event",
            res_id: this.eventId,
            views: [[false, "form"]],
            target: "current",
        });
    }

    onSeatsInput(ev) {
        const value = parseInt(ev.target.value, 10);
        this.state.newSeats = Math.max(1, Math.min(Number.isNaN(value) ? 8 : value, 20));
    }
}

registry.category("actions").add("event_designer.plan", EventDesignerPlan);
