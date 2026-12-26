# Manufacturing 3D Viewer Files

Static resources for a 3D product viewer that is not on `main` yet: the Babylon.js and glTF libraries, a style sheet, sample site files, an archive of Badger images, and copies of two QuantumBit logos. No build step deploys this folder, and nothing on `main` needs a file from it.

The names start with `RLM_MFG_`, except the two logo copies: `RLM_quantumBit_logo_sq` also ships in `unpackaged/post_qb_images` and `RLM_quantum_bit_logo` in `force-app`, where they are used under those names. The unmerged viewer code still uses four old names, so change them there when it lands: `Babylon`, `babylonjsloaders` and `gltf_validator` in the page `X3DVisualization`, and `revenuecloudRenderDrawStyling` in the component `renderDraw3DConfigurationPrototype`. Each now has `RLM_MFG_` in front.
