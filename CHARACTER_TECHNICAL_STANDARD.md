# المعيار التقني لشخصيات AFTERLIGHT (Ethan Cole)

## المقياس والمحاور
- 1 وحدة = 1 متر. الطول 1.776 م (المعيار 1.78). مقياس العقد 1.0 دائماً.
- Godot / glTF: ‏Y للأعلى، الشخصية تواجه **+Z**، يسارها **+X**.
- Blender: ‏Z للأعلى، تواجه **‎-Y**، يسارها **+X**.
- الأصل (0,0,0) على الأرض بين القدمين.

## الهيكل (53 عظمة، لا تغيير دون اقتراح مكتوب)
- الجذع: `Root` `pelvis` `spine_01` `spine_02` `spine_03` `neck_01` `head`
- الذراع (`_l`/`_r`): `clavicle` `upperarm` `lowerarm` `hand`
- الأصابع: `thumb|index|middle|ring|pinky` ‏+ `_01/_02/_03` + `_l`/`_r`
- الساق: `thigh` `calf` `foot` `ball`
- حد التأثير: 4 عظام للرأس الواحد.

## Root Motion
- عظمة `Root` ثابتة. اللعبة (`godot/scripts/locomotion.gd`) تحرك العقدة.
- الدورات: السرعة `velocity` لكل مقطع في `godot/ethan_loco/loco_clips.json`.
- البداية والتوقف والدوران: مسار `root` (x, z, yaw) في الملف نفسه.

## الحركات (30 إطاراً/ث)
- `Idle` و`Crouch_Idle` و`Crouch_Enter` و`Crouch_Exit`.
- الدورات: `<Gait>_<Dir>`، Gait = `Walk|Tac|Run|Crouch` وDir = `F|FL|L|BL|B|BR|R|FR`، و`Sprint_F`.
- `Start_<Gait>_<Dir>` و`Stop_<Gait>_<Dir>_<L|R>`.
- `Turn_<L|R><90|180>` و`Crouch_Turn_<L|R><90|180>`.
- السرعة الأمامية (م/ث): تكتيكي 0.95، مشي 1.35، جري 3.1، Sprint 5.5، انحناء 0.8.

## نقاط الربط (BoneAttachment3D)
| الاسم | العظمة | الاستعمال |
|---|---|---|
| hand_r / hand_l | `hand_r` / `hand_l` | السلاح الأساسي / يد الدعم |
| back | `spine_03` | بندقية أو حقيبة |
| chest | `spine_02` | سترة ومعدات |
| hip_r / thigh_r | `pelvis` / `thigh_r` | مسدس |
| head | `head` | خوذة ونظارات |

هذه أسماء العظام المعتمدة للربط فقط؛ إزاحة كل قطعة يحددها صاحبها.

## الأوزان
`tools/loco/skin.py` ينعّم أوزان الكتف والحوض والركبة في `ethan_loco.glb` (LOD0). لا يغير الشكل ولا العظام.

## الملكية
- الحركة: `godot/scripts/locomotion.gd`, `godot/ethan_loco/`, `tools/loco/`.
- التصويب وإعادة التلقيم والأسلحة والملابس: ملفات مستقلة لأصحابها.
- أي تغيير في العظام أو الأسماء أو المقياس يحتاج اقتراحاً مكتوباً أولاً.
