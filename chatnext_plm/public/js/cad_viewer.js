// Copyright (c) 2026, Hybrowlabs and contributors
// License: AGPL-3.0-or-later. See LICENSE.
// Small canvas viewer: orthographic, flat shaded, drag to rotate, wheel to zoom.
(function (root) {
	// Projects flat triangle and segment lists to screen space, far shapes first.
	function project(geometry, view, width, height) {
		const all = geometry.triangles.concat(geometry.segments);
		const low = [Infinity, Infinity, Infinity];
		const high = [-Infinity, -Infinity, -Infinity];
		all.forEach((value, i) => {
			low[i % 3] = Math.min(low[i % 3], value);
			high[i % 3] = Math.max(high[i % 3], value);
		});
		const centre = low.map((v, i) => (v + high[i]) / 2);
		const size = Math.hypot(...high.map((v, i) => v - low[i])) || 1;
		const scale = (Math.min(width, height) / size) * view.zoom;
		const [cy, sy] = [Math.cos(view.yaw), Math.sin(view.yaw)];
		const [cp, sp] = [Math.cos(view.pitch), Math.sin(view.pitch)];
		const rotate = (x, y, z) => {
			const rx = cy * x - sy * y;
			const ry = sy * x + cy * y;
			return [rx, cp * ry - sp * z, sp * ry + cp * z];
		};
		const shapes = [];
		const add = (list, corners) => {
			for (let i = 0; i + corners * 3 <= list.length; i += corners * 3) {
				const points = [];
				for (let c = 0; c < corners; c++) {
					const j = i + c * 3;
					points.push(rotate(list[j] - centre[0], list[j + 1] - centre[1], list[j + 2] - centre[2]));
				}
				let shade = 1;
				if (corners === 3) {
					const u = points[1].map((v, k) => v - points[0][k]);
					const v = points[2].map((w, k) => w - points[0][k]);
					const n = [u[1] * v[2] - u[2] * v[1], u[2] * v[0] - u[0] * v[2], u[0] * v[1] - u[1] * v[0]];
					shade = Math.abs(n[2]) / (Math.hypot(...n) || 1);
				}
				shapes.push({
					depth: points.reduce((sum, p) => sum + p[2], 0) / corners,
					shade,
					points: points.map((p) => [width / 2 + p[0] * scale, height / 2 - p[1] * scale]),
				});
			}
		};
		add(geometry.triangles, 3);
		add(geometry.segments, 2);
		return shapes.sort((a, b) => a.depth - b.depth);
	}

	function mount(canvas, geometry) {
		const view = { yaw: 0, pitch: 0, zoom: 0.9 };
		// Flat drawings open face on; solids open at an angle.
		if (geometry.triangles.length) Object.assign(view, { yaw: 0.6, pitch: -1.0 });
		const ctx = canvas.getContext("2d");
		let pending = false;
		const draw = () => {
			pending = false;
			ctx.clearRect(0, 0, canvas.width, canvas.height);
			project(geometry, view, canvas.width, canvas.height).forEach((shape) => {
				ctx.beginPath();
				shape.points.forEach((p, i) => (i ? ctx.lineTo(...p) : ctx.moveTo(...p)));
				if (shape.points.length === 3) {
					ctx.closePath();
					ctx.fillStyle = `hsl(210, 25%, ${30 + 50 * shape.shade}%)`;
					ctx.fill();
					// Stroking in the fill colour closes the anti-aliasing gap between neighbours.
					ctx.strokeStyle = ctx.fillStyle;
					ctx.lineJoin = "round";
					ctx.stroke();
				} else {
					ctx.strokeStyle = "#2b6cb0";
					ctx.stroke();
				}
			});
		};
		const redraw = () => {
			if (!pending) {
				pending = true;
				root.requestAnimationFrame(draw);
			}
		};
		canvas.addEventListener("pointerdown", (e) => canvas.setPointerCapture(e.pointerId));
		canvas.addEventListener("pointermove", (e) => {
			if (!e.buttons) return;
			view.yaw += e.movementX * 0.01;
			view.pitch += e.movementY * 0.01;
			redraw();
		});
		canvas.addEventListener("wheel", (e) => {
			e.preventDefault();
			view.zoom *= e.deltaY < 0 ? 1.1 : 0.9;
			redraw();
		});
		redraw();
	}

	const api = { project, mount };
	if (typeof module !== "undefined") module.exports = api;
	else root.chatnext_plm_cad = api;
})(typeof window !== "undefined" ? window : globalThis);
