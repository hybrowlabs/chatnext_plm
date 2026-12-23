// Copyright (c) 2026, Hybrowlabs and contributors
// License: AGPL-3.0-or-later. See LICENSE.
// DXF drawing view: pan and zoom, with text, blocks, dimensions and hatches.
// Loaded on demand through frappe.require, so three.js stays out of the desk bundle.
import { Box3, OrthographicCamera, Scene } from "three";
import { createRenderer, createThreeObjectsFromDXF, parseDxf, useCamera, useControls } from "dxf-render";

async function mount(container, text) {
	const { group, materials } = await createThreeObjectsFromDXF(parseDxf(text));
	const width = container.clientWidth || 760;
	const height = container.clientHeight || 460;
	const renderer = createRenderer();
	renderer.setPixelRatio(window.devicePixelRatio);
	renderer.setSize(width, height);
	renderer.setClearColor(0xffffff);
	container.appendChild(renderer.domElement);

	const scene = new Scene();
	scene.add(group);
	const half = width / height / 2;
	const camera = new OrthographicCamera(-half * 100, half * 100, 50, -50, 0.1, 1000);
	camera.position.z = 100;
	const controls = useControls();
	const orbit = controls.initControls(camera, renderer.domElement);
	useCamera().fitCameraToBox(new Box3().setFromObject(group), camera);
	controls.setTarget(camera.position.x, camera.position.y, 0);
	const draw = () => renderer.render(scene, camera);
	orbit.addEventListener("change", draw);
	draw();

	// Browsers allow only a few WebGL contexts, so the caller must release each one.
	return () => {
		controls.cleanup();
		group.traverse((object) => object.geometry && object.geometry.dispose());
		materials.disposeAll();
		renderer.dispose();
		renderer.forceContextLoss();
		renderer.domElement.remove();
	};
}

window.chatnext_plm_dxf = { mount };
