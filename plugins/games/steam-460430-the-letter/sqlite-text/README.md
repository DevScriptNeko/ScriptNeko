# The Letter — SQLite language-column subsets



Disabled exact-source experimental recipes for one local Windows edition. Four manually chosen alternatives import only plain values from the named language column: EN (1,401 values in two databases), CN (47,382 across three), RU (20,083 across three) and ZH (47,388 across three). CN/ZH are the original column labels; their precise mapping to regional language variants and use by the game are not independently verified. The larger `vntext.sq` has no EN column, so EN is not a full story profile. Actual in-game use, runtime compatibility and complete localization are not verified.



Each recipe replaces the selected existing language column, not a newly created language. Control-bearing, empty and unsupported values are omitted. Sources are exact SHA-256 pinned, no automatic cross-language pairing is performed, and all other tables/fields must stay unchanged. Use the separately enabled `vn_letter_sqlite` format and `vn_unity_container:loose` transport. The source database bytes and labels remain the user's local data.



Full host test and native facts are recorded separately. No game assets, text, executable, keys or commercial data are distributed. No game was executed. Ownership and format support do not confer distribution rights; no legal guarantee is made.



These recipes read only the pinned database files and do not incorporate SQLite journal or WAL sidecars. The three files had no such sidecars during local inspection; other installations must provide a closed, consistent snapshot.


### Static loader references (3 November 2026)

In the examined local edition, static metadata and instruction-reference analysis of the managed Unity assembly found that initialization references constants bound to the three profiled database filenames. It also found direct references from localization service methods to the method that queries the profiled table. These observations support the association between the files and the localization system; they do not prove which branch executes, which language columns are used for a particular scene, or that rebuilt files work in the game. The assembly is not part of the profile and is not fingerprint-pinned by it, so this observation must not be generalized to other installations.

No game execution was performed for this static analysis. The previously stated limits for English story data, CN/ZH interpretation, sidecars, temporary files and runtime compatibility still apply.
