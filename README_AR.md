# RTK Desktop Bridge — حزمة Windows الكاملة

**ملف ZIP واحد. سكربت تثبيت واحد. محرك RTK الأصلي + جسر Claude Desktop.**

هذا مشروع مستقل يربط أدوات RTK بـ Claude Desktop عبر خادم MCP محلي يعمل بنظام stdio. يقوم GitHub Actions ببناء نسخة RTK الكاملة مع محرك الضغط وربط MSVC CRT ثابت، ثم يضمّن Python Runtime الرسمي لويندوز والجسر وينشئ ملف ZIP واحداً للمستخدم النهائي.

> المشروع غير تابع لشركة Anthropic أو RTK AI Labs ولا يحظى بتأييدهما.

> **نسخة المصدر المثبّتة:** يبني هذا الإصدار لقطة RTK التي اختُبرت مع هذا التكامل. رقم الحزمة في Cargo هو `0.49.0`؛ وهذه ليست تلقائياً أحدث نسخة upstream. لا تحدّث المصدر قبل إعادة اختبار الـ patch ومحرك Engine والترخيص والتثبيت على جهاز نظيف.

## ماذا يتضمن الملف الذي سيحمّله المستخدم؟

`RTK-Desktop-Bridge-Setup-Windows-x64.zip` يتضمن:

- `rtk.exe`: محرك RTK الكامل المبني مع ميزة `engine` ومحوّل Desktop Posthook.
- `bridge/rtk_desktop_mcp.py`: خادم MCP يعتمد على مكتبات Python القياسية فقط.
- `python/`: نسخة Python Embeddable خاصة بالتطبيق، تشمل المكتبة القياسية وملفات VCRUNTIME المحلية غير المعدلة كما تأتي ضمن حزمة Python الرسمية؛ لا يحتاج المستخدم إلى تثبيت Python مستقلاً.
- إعداد Pipeline، وسكربتات التثبيت والإزالة، والتراخيص، ونسخة مصدر RTK والـ patch المثبتين.

الحزمة أكبر من نسخة Bridge وحدها لأنها تتضمن محرك RTK وبيئة Python ومصدر RTK. لكنها لا تتضمن Visual Studio أو C++ Build Tools.

## التثبيت للمستخدم النهائي

1. ثبّت Claude Desktop لنظام Windows.
2. حمّل ملف ZIP وفك ضغطه.
3. انقر مرتين على `Install.cmd`، أو شغّل `Install.ps1` من PowerShell:

   ```powershell
   Set-ExecutionPolicy -Scope Process Bypass
   .\Install.ps1
   ```

4. لا يحتاج المستخدم إلى Visual Studio أو C++ Build Tools أو Python مثبت على النظام أو صلاحيات Administrator أو تثبيت Runtime منفصل. يُبنى RTK بربط ثابت، وتحتوي بيئة Python الرسمية على ملفات VCRUNTIME المحلية الخاصة بها.
5. أغلق Claude Desktop بالكامل وافتحه من جديد.
6. اطلب من Claude استدعاء `rtk_status` للتأكد من وجود محرك RTK ومحوّل Posthook وصحة Pipeline.

التثبيت خاص بالمستخدم داخل `%LOCALAPPDATA%\RTK\ClaudeDesktopBridge`. ينشئ المثبّت نسخة احتياطية من إعدادات Claude قبل تعديلها، ويحافظ على خوادم MCP الأخرى.

## ما الذي يفعله الجسر؟ وما الذي لا يفعله؟

- يوفر أدوات مثل `rtk_run` و`rtk_shell` و`rtk_read` و`rtk_search` و`rtk_tree` و`rtk_git` و`rtk_status`. أوامر npm وpnpm وCargo تمر عبر `rtk_run`، ولإظهار أدوات التشخيص والاختصارات اضبط `RTK_DESKTOP_DIAGNOSTICS=1`.
- تُسجل أحجام المخرجات فقط (دون المحتوى) في `usage.jsonl`، ولإيقاف ذلك اضبط `RTK_DESKTOP_LOG=0`.
- المخرجات المقصوصة تُحفظ كاملة دون ترشيح في مجلد `recall/` (آخر 50 ملفاً)، وقد تحتوي أسراراً طبعها أمر ما.
- يعمل محلياً عبر MCP stdio ولا يفتح منفذ شبكة.
- يجب على Claude استدعاء أدوات RTK. لا يعترض الجسر تلقائياً أدوات Claude Desktop الداخلية.
- يستخدم `rtk_tree` و`rtk_search` مسارات Python احتياطية آمنة على Windows عند غياب الاعتماديات المناسبة.
- قد تختصر المعالجة أجزاء من المخرجات. احتفظ بمعرّفات الاسترجاع واستخدم `rtk recall` قبل اتخاذ قرار يعتمد على محتوى محذوف من العرض المختصر.

## البناء والنشر (للمحافظين على المشروع)

يتضمن المستودع أرشيف مصدر RTK الأصلي المستخدم كخط أساس داخل `vendor/`. يقوم Workflow الخاص بالإصدار بما يلي:

1. التحقق من SHA-256 لأرشيف المصدر وإصدار RTK.
2. تطبيق `patches/rtk-desktop-posthook.patch` وإيقاف البناء إن لم يعد قابلاً للتطبيق.
3. بناء RTK على خادم Windows تابع لـ GitHub Actions باستخدام Rust 1.91.0 وأدوات MSVC الموجودة مسبقاً على الخادم.
4. تحميل Python 3.14.11 Embeddable الرسمي والتحقق من SHA-256.
5. التأكد من وجود ملفات VCRUNTIME المحلية في حزمة Python، ومن عدم اعتماد rtk.exe على MSVC CRT ديناميكي.
6. تجميع الملفات والتحقق من RTK Adapter وMCP handshake ثم إنشاء ZIP وملف SHA-256.

المستخدم النهائي لا يحتاج إلى Rust أو Cargo أو Python أو Visual Studio أو C++ Build Tools أو صلاحيات Administrator أو تنزيل Runtime إضافي.

### بناء محلي للمحافظين على المشروع

يحتاج المطوّر إلى Rust 1.91.0 وGit وWindows MSVC Build Tools، ثم يشغّل:

```powershell
Set-ExecutionPolicy -Scope Process Bypass
.\scripts\build-bundle.ps1
```

يحمّل هذا السكربت Python Runtime ويتحقق من SHA-256 ثم يُنشئ الحزمة داخل `dist/`. لا يحتاج المثبّت النهائي إلى تنزيل أي مكونات إضافية. لا يشغّل المستخدم النهائي هذا السكربت.

### النشر على GitHub

اتبع [GITHUB_PUBLISHING.md](GITHUB_PUBLISHING.md). ارفع المستودع وشغّل اختبارات CI. بناء الحزمة التنفيذية الكاملة محمي عمداً حتى تتم مراجعة شروط إعادة توزيع RTK Engine، ثم يضبط مالك المستودع المتغير `RTK_ENGINE_DISTRIBUTION_APPROVED=true` بعد حسم هذه المسألة.

تكون خوادم Windows القياسية المستضافة من GitHub مجانية للمستودعات العامة وفق سياسة Actions الحالية. المستودعات الخاصة تخضع لحصص الخطة والفوترة.

## ملاحظات الاختبار وقياس التوكنز

نسبة 44.26% التي ظهرت سابقاً كانت **تقديراً محلياً باستخدام `ctok` لمخرج واحد لقائمة ملفات**، وليست عدّاً رسمياً من Anthropic ولا تمثل استهلاك محادثة Claude كاملاً. لا تستخدمها كضمان تسويقي عام.

## ملخص التراخيص

- كود Bridge الأصلي: MIT، راجع `LICENSE`.
- Patch صغير لواجهة RTK CLI: Apache-2.0، راجع `licenses/LICENSE-APACHE-2.0.txt` و`patches/README.md`.
- مصدر RTK والحزمة التنفيذية `rtk.exe`: تبقى خاضعة لتراخيص RTK الأصلية، بما فيها `engine/LICENSE` (BUSL-1.1 مع Additional Use Grant) و`LICENSE` (Apache-2.0). لا يعيد هذا المشروع ترخيصها.
- ملفات Python وMicrosoft تحتفظ بشروطها الأصلية. راجع `THIRD_PARTY_NOTICES.md` ومجلد `licenses/`.

راجع دائماً ترخيص RTK Engine للإصدار المحدد قبل إعادة التوزيع أو الاستخدام. يتضمن الترخيص Additional Use Grant بصياغة محددة؛ احصل على توضيح مكتوب من RTK AI Labs إذا كان التوزيع أو الاستخدام المخطط يتجاوز ذلك المنح، وخصوصاً الاستخدام التجاري أو المستضاف.


### التشخيص ودقة مخرجات Git

يمكن تشغيل المثبّت باستخدام `-EnableDiagnostics` لإظهار أدوات التشخيص. يحتفظ المثبّت بهذا الاختيار عند إعادة التثبيت، ويمكن استخدام `-DisableDiagnostics` لإيقافه. التشخيص معطّل افتراضياً لتقليل قائمة الأدوات المعروضة.

للحفاظ على المعلومات كاملة، تنفّذ أداة `rtk_git` أوامر `diff` و`log` و`show` و`blame` و`branch -a/--all` بواسطة Git الأصلي بدلاً من التنسيق المختصر لـ RTK؛ لأن التنسيق المختصر أظهر حالات حذف أجزاء من الفروقات أو الفروع البعيدة. في هذه الأوامر نعطي الأولوية لاكتمال المعلومات على ضغط المخرجات. يجب أن يكون Git for Windows متاحاً في PATH.

يوجد ملف تعليمات Claude بعد التثبيت في `%LOCALAPPDATA%\RTK\ClaudeDesktopBridge\config\CLAUDE_DESKTOP_INSTRUCTIONS.md`. ينسخه المثبّت إلى هذا المكان، لكنه لا يعدّل تعليمات Claude الشخصية تلقائياً؛ انسخ محتواه إلى تعليمات Claude إذا أردت تفعيل تفضيل أدوات RTK.
