# Ethan Cole — سجل الحالة

آخر تحديث: 2026-12-30. **المرحلة 1 غير مكتملة: لا يوجد نموذج ولا صور ولا GLB.**

## العائق الوحيد المعروف قبل أول تشغيل
الملف `.github/workflows/ethan-cole-build.yml` غير موجود. محاولة المساعد إضافته رُفضت من GitHub:
`403 Resource not accessible by integration`. يضيفه مالك المستودع على فرع `art/ethan-cole`
بنسخ `docs/art/ethan-cole-build-workflow.yml`.

## تدقيق قبل التشغيل (بالقراءة، دون تشغيل)
- أسماء مجلدات وملفات targets للوجه في MPFB عند الإصدار المثبّت: روجعت (head, chin, nose, mouth, cheek, eyes, ears).
- توقيع `add_mhclo_asset` و`create_human` في `humanservice.py`: يتوافق مع الاستدعاءات.
- `blender-4.5.11-linux-x64.tar.xz` موجود في أرشيف Blender.
- لم يُتحقق منه: أسماء الملفات داخل حزمة system assets، وبصمات actions المثبّتة، وسلوك السكربتات عند التشغيل.

## التالي
- بعد التشغيل تظهر المخرجات أو سجل الخطأ في `art/characters/ethan-cole/head-test/`.
- الجسم والملابس متوقفة حتى مراجعة الرأس.
- `tools/blender/build_base.py`: اختبار سابق للجسم، لا يستدعيه القالب الحالي.
