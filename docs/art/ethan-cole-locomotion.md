# Ethan: الحركة الأساسية

مدمجة في `godot/main.tscn` ومختبرة داخل Godot 4.5.1 (headless، حاسوب).

- المتحكم: `godot/scripts/locomotion.gd`. المقاطع: `godot/ethan_loco/` (من `tools/loco/bake.py`).
- الأزرار: الأسهم، Shift جري، Space ركض سريع، C انحناء، T تكتيكي، F حركة جانبية.
- `tools/loco/controller.py` لا يتضمن تصحيحات القدم الجديدة؛ المرجع هو الاختبارات أدناه.

```
godot --headless --path godot --import
godot --headless --path godot -s tests/test_locomotion.gd
godot --headless --path godot -s tests/test_main_scene.gd
```

## متبقٍّ
- ثنيات الجلد في الإبط والحوض والركبة تحتاج أوزاناً أو أشكالاً تصحيحية على النموذج.
- الحركات مولّدة إجرائياً وليست Motion Capture.
- أزرار Aim/Shoot المؤقتة أزيلت من المشهد الرئيسي (ملفاتها القديمة باقية).
- لم يُختبر على Android.
