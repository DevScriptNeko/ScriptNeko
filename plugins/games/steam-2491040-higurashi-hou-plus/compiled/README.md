# Higurashi When They Cry Hou+ — native compiled dialogue and graphics

Select the exact local Windows source set and either English or Japanese. The MGSC compiler and runtime operation arities were independently compared, and the native directory, branch and line offsets are verified by the parser. The new Hou+ logical operations are enabled only for their exact compiler contract.

This local edition includes 1,101 explicit native speaker labels. Other lines remain unassigned.

Graphics use the same exact qualified inputs as the separate graphics recipe. Native edits preserve the other dialogue language and opaque source structures. Version 1.1 also edits 500 fields per language from the tips, fragments and music room tables. Version 1.2 adds 65 Unity textures from `resources.assets` and `sharedassets0.assets` in the installed Windows 2019.4.40f1 edition. Tests cover raw, BC1 and BC3 texture edits. BC1 textures in this edition are opaque and the codec preserves that constraint. Legacy projects retain their original recipe.

The stock `OutputLineAll` calls contain formatting and one alphanumeric message reached by the Unity editor's test branch. The two opening videos have Japanese graphics containing text, and the English variant has English subtitles baked into the video. Video editing, in-game execution and font behavior remain outside this verification. No original game resources are included.
