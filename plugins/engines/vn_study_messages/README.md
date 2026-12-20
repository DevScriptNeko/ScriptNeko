# Study Steady multilingual chat labels

This optional GPL-3.0-only provider extends the local vn_entis_plain XScript codec. The two new keys are the selected locale's title attribute on open_line_msg and name attribute on line_img. Every other attribute, the image resource reference and existing XML controls remain untouched. Existing dialogue and menu keys are retained in source order. The three source profiles are data-only and do not require any vendor binary.

The archive layer uses the existing NOA implementation. Format references include the [GARbro NOA reader](https://github.com/morkt/GARbro/blob/master/ArcFormats/Entis/ArcNOA.cs) under MIT. No external code is incorporated. The [GARbro lossless image reader](https://github.com/morkt/GARbro/blob/master/ArcFormats/Entis/EriReader.cs#L628) does not establish support for this build's lossy movies. No PSB library is imported or used.
