# The Letter native data

Target: the exact local Windows Steam edition, app 460430, Unity 2019.3.6f1.
No game execution, game code redistribution or original assets are included.

## Text

The native XML command enum identifies speech 1, question 3 and choice 4.
Static metadata and inert IL inspection confirm that their `vntext` fields feed
the corresponding dialogue and choice controls. Only speech has a source actor
name. All other attributes, including branch consequences and voice identifiers,
remain unchanged. The renderer preserves ordered `[i]`, `[/i]`, `[b]`, `[/b]` tokens.

Inactive command 0 fields are editor data. Notifications and achievements use
localization identifiers; those fields must not be treated as literal dialogue.
The seven empty speech fields are not translation rows.

The two English UI databases contain 1,420 values. A separate SQLite variant
admits the 19 journal/letter/contact fields excluded by the legacy plain filter.
Their observed `<b>`, `</b>`, newline and email packets must remain byte-for-byte
identical and ordered; surrounding text may change. All 1,420 fields passed
native SDK updates and fresh reads, with all other columns and schema unchanged.

## Images

The full inventory has 1,173 positive Texture2D records and 23 empty placeholders:
702 BC3, 248 BC1, 200 RGBA32 and 23 RGB24. There are 59 image-bearing UnityFS bundles
and three loose SerializedFile/resource pairs. Every empty record stays opaque.

The explicit 2019 layout uses uint32 StreamingInfo offsets and lengths. A
separate writer appends changed native payloads and preserves original resource
prefixes, unknown object data, names, mip geometry and flags. BC1/BC3 edits may
promote to ordinary RGBA32 to represent arbitrary translated colors losslessly.
RGB24 retains opaque alpha; metadata and alpha semantics are not guessed.

Editor images use top-left coordinates; native texture rows are bottom-up.
An owned asymmetric fixture verifies both the display orientation and inverse
write mapping. Every mip and tile retains its identity across promotion.

## Loader boundary

The reviewed local `YYMBase.AssetService` calls the original one-argument
`AssetBundle.LoadFromFile` overload. The loader and its CRC policy are unchanged.
The graphics package binds the exact original UnityPlayer, managed game assembly,
AssetBundle engine module and root bundle manifest as read-only native inputs.
Build-time `.manifest` text files are not supplied to this direct load call.
Other editions, loaders, animation semantics and custom rendering remain unverified.

## Primary format references

- [AssetStudio Texture2D fields](https://github.com/Perfare/AssetStudio/blob/d158e864b556b5970709c2a52e47944d53aa98a2/AssetStudio/Classes/Texture2D.cs), MIT.
- [Unity 2019.3 AssetBundle bindings](https://github.com/Unity-Technologies/UnityCsReference/blob/aff04597e254fa08e9725e76ed28a1fd3a1aadb2/Modules/AssetBundle/Managed/AssetBundle.bindings.cs), Unity Reference Only License; facts only, no implementation copied.
- [Unity 2019.3 GetPixels](https://docs.unity3d.com/2019.3/Documentation/ScriptReference/Texture2D.GetPixels.html), documented native row order.

The implementation is independent. Test fixtures are owned synthetic data.
