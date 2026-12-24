// Copyright (c) 2026, Hybrowlabs and contributors
// License: AGPL-3.0-or-later. See LICENSE.
// Shaded 3D view of STL, STEP and GLB models: rotate, pan and zoom.
// Loaded on demand through frappe.require, so three.js stays out of the desk bundle.
import {
	Box3, BufferGeometry, DirectionalLight, DoubleSide, EdgesGeometry, Float32BufferAttribute, Group,
	HemisphereLight, LineBasicMaterial, LineSegments, LoadingManager, Mesh, MeshStandardMaterial, PerspectiveCamera, Scene,
	Vector3, WebGLRenderer,
} from "three";
import { OrbitControls } from "three/examples/jsm/controls/OrbitControls.js";
import { GLTFLoader } from "three/examples/jsm/loaders/GLTFLoader.js";
import { STLLoader } from "three/examples/jsm/loaders/STLLoader.js";

// The STEP reader (occt-import-js, LGPL-2.1) runs unmodified in its own worker.
const STEP_READER = "/assets/chatnext_plm/node_modules/occt-import-js/dist/occt-import-js-worker.js";

function material(rgb) {
	const result = new MeshStandardMaterial({
		color: 0xb4bcc4, metalness: 0.1, roughness: 0.6, side: DoubleSide,
	});
	if (rgb) result.color.setRGB(...rgb);
	return result;
}

function step_mesh(data) {
	const geometry = new BufferGeometry();
	geometry.setAttribute("position", new Float32BufferAttribute(data.attributes.position.array, 3));
	geometry.setIndex(data.index.array);
	if (data.attributes.normal) {
		geometry.setAttribute("normal", new Float32BufferAttribute(data.attributes.normal.array, 3));
	} else {
		geometry.computeVertexNormals();
	}
	return new Mesh(geometry, material(data.color));
}

function read_step(bytes) {
	const worker = new Worker(STEP_READER);
	const model = new Promise((resolve, reject) => {
		worker.onerror = () => reject(new Error("The STEP reader could not be loaded."));
		worker.onmessage = ({ data }) => {
			if (!data.success) return reject(new Error("The STEP file could not be read."));
			const group = new Group();
			data.meshes.forEach((mesh) => group.add(step_mesh(mesh)));
			resolve(group);
		};
	}).finally(() => worker.terminate());
	worker.postMessage({ format: "step", buffer: bytes, params: null });
	return model;
}

async function load(format, bytes) {
	if (format === "STL") {
		const geometry = new STLLoader().parse(bytes.buffer);
		// Exporters often store zero normals, which would render black.
		geometry.computeVertexNormals();
		return new Mesh(geometry, material());
	}
	if (format === "GLB") {
		// Nothing outside the file itself may be requested.
		const manager = new LoadingManager();
		manager.setURLModifier((url) => (/^(data|blob):/.test(url) ? url : "data:,"));
		return (await new GLTFLoader(manager).parseAsync(bytes.buffer, "")).scene;
	}
	return read_step(bytes);
}

// Lines along the sharp edges. Finding them takes long on a large model, which goes without.
const EDGED_CORNERS = 150000;

function finish(model) {
	const meshes = [];
	model.traverse((child) => child.isMesh && meshes.push(child));
	const corners = meshes.reduce((sum, { geometry }) => sum + (geometry.index || geometry.attributes.position).count, 0);
	meshes.forEach((mesh) => {
		// Bare metal reflects its surroundings; there are none here, so it would be near black.
		[].concat(mesh.material).forEach((item) => (item.metalness = Math.min(item.metalness || 0, 0.1)));
		if (corners > EDGED_CORNERS) return;
		mesh.add(new LineSegments(new EdgesGeometry(mesh.geometry, 30), new LineBasicMaterial({ color: 0x4b5563 })));
	});
}

// Where the camera stands for each named view. Every model is drawn with Y up.
const VIEWS = { iso: [1, 0.8, 1], front: [0, 0, 1], top: [0, 1, 0], side: [1, 0, 0] };
const UP = new Vector3(0, 1, 0);

function release_object(object) {
	object.traverse((child) => {
		if (!child.geometry) return;
		child.geometry.dispose();
		[].concat(child.material).forEach((item) => item.dispose());
	});
}

// On a page the wheel must keep scrolling it, so a model zooms only while it is being used.
function zoom_while_used(controls, canvas) {
	controls.enableZoom = false;
	canvas.addEventListener("pointerdown", () => (controls.enableZoom = true));
	canvas.addEventListener("pointerleave", () => (controls.enableZoom = false));
}

// Returns a function that releases the view. It also carries `look(name)`, which moves the
// camera to one of VIEWS, and `turn(degrees)`, which turns the model about its upright axis.
async function mount(container, format, url, { in_page = false } = {}) {
	const response = await fetch(url, { credentials: "same-origin" });
	if (!response.ok) throw new Error("The model could not be downloaded.");
	const bytes = new Uint8Array(await response.arrayBuffer());
	const model = await load(format, bytes);
	// STL and STEP files have Z up.
	if (format !== "GLB") model.rotation.x = -Math.PI / 2;
	finish(model);
	const box = new Box3().setFromObject(model);
	if (box.isEmpty()) throw new Error("The model has nothing to draw.");

	const width = container.clientWidth || 760;
	const height = container.clientHeight || 460;
	const renderer = new WebGLRenderer({ antialias: true, alpha: true });
	renderer.setPixelRatio(window.devicePixelRatio);
	renderer.setSize(width, height);
	container.appendChild(renderer.domElement);

	const camera = new PerspectiveCamera(45, width / height);
	camera.add(new DirectionalLight(0xffffff, 1.5));
	const scene = new Scene();
	scene.add(camera, new HemisphereLight(0xffffff, 0x808080, 2), model);

	const center = box.getCenter(new Vector3());
	const radius = box.getSize(new Vector3()).length() / 2 || 1;
	const distance = radius / Math.sin((camera.fov * Math.PI) / 360);
	camera.near = distance / 100;
	camera.far = distance * 100;
	camera.updateProjectionMatrix();

	const controls = new OrbitControls(camera, renderer.domElement);
	controls.target.copy(center);
	if (in_page) zoom_while_used(controls, renderer.domElement);
	const draw = () => renderer.render(scene, camera);
	controls.addEventListener("change", draw);
	const look = (name) => {
		controls.target.copy(center);
		camera.position.copy(center).add(new Vector3(...VIEWS[name]).setLength(distance));
		controls.update();
		draw();
	};
	const turn = (degrees) => {
		const offset = camera.position.clone().sub(controls.target);
		offset.applyAxisAngle(UP, (degrees * Math.PI) / 180);
		camera.position.copy(controls.target).add(offset);
		controls.update();
		draw();
	};
	look("iso");

	const resized = new ResizeObserver(() => {
		const { clientWidth, clientHeight } = container;
		if (!clientWidth || !clientHeight) return;
		renderer.setSize(clientWidth, clientHeight);
		camera.aspect = clientWidth / clientHeight;
		camera.updateProjectionMatrix();
		draw();
	});
	resized.observe(container);

	// Browsers allow only a few WebGL contexts, so the caller must release each one.
	const release = () => {
		resized.disconnect();
		controls.dispose();
		release_object(model);
		renderer.dispose();
		renderer.forceContextLoss();
		renderer.domElement.remove();
	};
	return Object.assign(release, { look, turn });
}

window.chatnext_plm_3d = { mount };
