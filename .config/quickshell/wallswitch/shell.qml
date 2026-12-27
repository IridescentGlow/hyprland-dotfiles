// Wallswitch: a full-screen wallpaper carousel of slanted glass shards.
//
// Launched by launch.sh, which passes:
//   WALLSWITCH_INDEX    TSV of "wallpaper<TAB>thumbnail"
//   WALLSWITCH_CURRENT  the wallpaper currently set (preselected)
//   WALLSWITCH_MONITOR  the monitor to open on
//   WALLSWITCH_JP       1 in Japanese mode (hypr/jp/jp.sh): adds the heading
//
// Keys: ←/→ h/l a/d Tab · Home/End · Enter/Space apply · Esc/q close
// Mouse: wheel to scroll, click a shard to focus it, click the focused one to
// apply, click the backdrop to close.
import QtQuick
import QtQuick.Effects
import QtQuick.Shapes
import Quickshell
import Quickshell.Io
import Quickshell.Wayland

ShellRoot {
    id: shell

    readonly property string syncScript: Quickshell.env("HOME") + "/.config/hypr/scripts/wallpaper-sync.sh"
    readonly property string currentPath: Quickshell.env("WALLSWITCH_CURRENT") ?? ""
    readonly property string monitor: Quickshell.env("WALLSWITCH_MONITOR") ?? ""

    readonly property bool jp: (Quickshell.env("WALLSWITCH_JP") ?? "") === "1"

    function kanji(n) {      // 1..999: 八十四
        const digit = "〇一二三四五六七八九", put = (d, unit) => d ? (d > 1 ? digit[d] : "") + unit : "";
        return put(Math.floor(n / 100), "百") + put(Math.floor(n / 10) % 10, "十") + (n % 10 ? digit[n % 10] : "");
    }

    FileView {
        id: indexFile
        path: Quickshell.env("WALLSWITCH_INDEX") ?? ""
        blockLoading: true
    }

    readonly property var walls: indexFile.text().split("\n").filter(l => l.includes("\t")).map(l => {
        const [path, thumb] = l.split("\t");
        return { path, thumb };
    })

    // launch.sh calls this when the toggle key is pressed while open, so
    // closing by keybind gets the same fade as Esc.
    IpcHandler {
        target: "wallswitch"
        function close(): void { stage.close(); }
    }

    function fileUrl(p) {
        return "file://" + p.split("/").map(encodeURIComponent).join("/");
    }

    PanelWindow {
        id: win

        screen: Quickshell.screens.find(s => s.name === shell.monitor) ?? Quickshell.screens[0]
        anchors { top: true; bottom: true; left: true; right: true }
        exclusionMode: ExclusionMode.Ignore
        color: "transparent"
        WlrLayershell.layer: WlrLayer.Overlay
        WlrLayershell.keyboardFocus: WlrKeyboardFocus.Exclusive
        WlrLayershell.namespace: "wallswitch"

        Item {
            id: stage
            anchors.fill: parent
            focus: true

            readonly property int count: shell.walls.length
            property int current: Math.max(0, shell.walls.findIndex(w => w.path === shell.currentPath))
            property bool closing: false
            property bool applying: false
            property real intro: 0

            // Shard geometry, relative to the screen so both monitors look alike.
            readonly property real cardH: height * 0.54
            readonly property real selW: width * 0.54
            readonly property real slimW: width * 0.042
            readonly property real gap: width * 0.009
            property real slant: 0.23 // horizontal lean per pixel of height

            // The strip is an endless ring. `pos` is the continuous scroll
            // position it is drawn at; it eases toward `current` along the
            // shorter way round, so rapid steps blend into one motion.
            property real pos: 0 // set once in onCompleted; a binding would fight `scroll`
            property real zoom: 0 // 0 = carousel, 1 = hero fills the screen

            function ringDelta(from, to) {
                let d = ((to - from) % count + count) % count;
                return d > count / 2 ? d - count : d;
            }

            function goTo(i) {
                if (closing || applying || count === 0)
                    return;
                const delta = ringDelta(pos, i);
                if (Math.abs(delta) > 0.01)
                    (delta < 0 ? leftChevron : rightChevron).kick();
                current = i;
                scroll.to = pos + delta;
                scroll.restart();
            }

            function step(n) {
                goTo(((current + n) % count + count) % count);
            }

            function jump(i) {
                goTo(i);
            }

            NumberAnimation {
                id: scroll
                target: stage; property: "pos"
                duration: 560; easing.type: Easing.OutExpo
            }

            function apply() {
                if (closing || applying || count === 0)
                    return;
                const path = shell.walls[current].path;
                if (path !== shell.currentPath)
                    Quickshell.execDetached([shell.syncScript, path]);
                applying = true;
                applyOut.start();
            }

            function close() {
                if (closing || applying)
                    return;
                closing = true;
                closeOut.start();
            }

            Component.onCompleted: {
                if (count === 0)
                    Qt.quit();
                pos = current;
                introAnim.start();
            }

            NumberAnimation {
                id: introAnim
                target: stage; property: "intro"
                from: 0; to: 1; duration: 700; easing.type: Easing.OutCubic
            }

            // The hero shard surges out flat toward the screen edges while the
            // overlay dissolves. The real wallpaper's wipe starts underneath
            // within ~0.1 s, so the dissolve lands mid-wipe and the switch reads
            // as one motion instead of "animation, wait, then wipe".
            SequentialAnimation {
                id: applyOut
                ParallelAnimation {
                    NumberAnimation { target: stage; property: "zoom"; to: 1; duration: 380; easing.type: Easing.OutExpo }
                    NumberAnimation { target: stage; property: "slant"; to: 0; duration: 380; easing.type: Easing.OutExpo }
                    SequentialAnimation {
                        PauseAnimation { duration: 80 }
                        NumberAnimation { target: stage; property: "opacity"; to: 0; duration: 300; easing.type: Easing.InQuad }
                    }
                }
                ScriptAction { script: Qt.quit() }
            }

            ParallelAnimation {
                id: closeOut
                NumberAnimation { target: stage; property: "opacity"; to: 0; duration: 260; easing.type: Easing.InCubic }
                NumberAnimation { target: stage; property: "scale"; to: 1.04; duration: 260; easing.type: Easing.InCubic }
                onFinished: Qt.quit()
            }

            Keys.onPressed: event => {
                switch (event.key) {
                case Qt.Key_Left: case Qt.Key_H: case Qt.Key_A: case Qt.Key_Backtab:
                    stage.step(-1); break;
                case Qt.Key_Right: case Qt.Key_L: case Qt.Key_D: case Qt.Key_Tab:
                    stage.step(1); break;
                case Qt.Key_Home:
                    stage.jump(0); break;
                case Qt.Key_End:
                    stage.jump(stage.count - 1); break;
                case Qt.Key_Return: case Qt.Key_Enter: case Qt.Key_Space:
                    stage.apply(); break;
                case Qt.Key_Escape: case Qt.Key_Q:
                    stage.close(); break;
                default:
                    return;
                }
                event.accepted = true;
            }

            // ---- backdrop: the focused wallpaper, blurred and dimmed --------
            Item {
                id: backdrop
                anchors.fill: parent
                anchors.margins: -120 // hide the blur's soft edges off-screen
                opacity: stage.intro * (stage.applying ? 0 : 1)
                Behavior on opacity { NumberAnimation { duration: 500 } }

                layer.enabled: true
                layer.effect: MultiEffect {
                    blurEnabled: true
                    blur: 1
                    blurMax: 64
                    saturation: 0.25
                    brightness: -0.18
                }

                Repeater {
                    model: shell.walls
                    Image {
                        required property int index
                        required property var modelData
                        anchors.fill: parent
                        source: shell.fileUrl(modelData.thumb)
                        sourceSize.height: 360
                        fillMode: Image.PreserveAspectCrop
                        asynchronous: true
                        opacity: index === stage.current ? 1 : 0
                        visible: opacity > 0
                        Behavior on opacity { NumberAnimation { duration: 650; easing.type: Easing.OutCubic } }
                    }
                }
            }

            // Darken + vignette so the shards float above the backdrop.
            Shape {
                anchors.fill: parent
                opacity: stage.intro * (stage.applying ? 0 : 1)
                Behavior on opacity { NumberAnimation { duration: 500 } }
                ShapePath {
                    strokeColor: "transparent"
                    fillGradient: RadialGradient {
                        centerX: stage.width / 2; centerY: stage.height / 2
                        focalX: centerX; focalY: centerY
                        centerRadius: Math.hypot(stage.width, stage.height) / 2
                        focalRadius: 0
                        GradientStop { position: 0.0; color: Qt.rgba(0, 0, 0, 0.28) }
                        GradientStop { position: 0.6; color: Qt.rgba(0, 0, 0, 0.45) }
                        GradientStop { position: 1.0; color: Qt.rgba(0, 0, 0, 0.82) }
                    }
                    PathRectangle { width: stage.width; height: stage.height }
                }
            }

            // Click on empty space closes; the wheel scrolls anywhere.
            MouseArea {
                anchors.fill: parent
                onClicked: stage.close()
            }

            WheelHandler {
                property real acc: 0
                acceptedDevices: PointerDevice.Mouse | PointerDevice.TouchPad
                onWheel: event => {
                    acc += event.angleDelta.y !== 0 ? -event.angleDelta.y : event.angleDelta.x;
                    while (Math.abs(acc) >= 120) {
                        stage.step(acc > 0 ? 1 : -1);
                        acc -= acc > 0 ? 120 : -120;
                    }
                }
            }

            // ---- the shards -------------------------------------------------
            Repeater {
                id: shards
                model: shell.walls

                Item {
                    id: card

                    required property int index
                    required property var modelData

                    // Signed, continuous distance from the centre of the ring.
                    readonly property real d: stage.ringDelta(stage.pos, index)
                    readonly property real ad: Math.abs(d)
                    readonly property real lift: Math.max(0, 1 - ad) // 1 = hero, 0 = side shard
                    readonly property bool sel: index === stage.current
                    readonly property real z1: sel ? stage.zoom : 0
                    readonly property real lean: stage.slant * height / 2
                    property real appear: 0

                    function mix(a, b, t) { return a + (b - a) * t; }

                    // Centre-to-centre spacing: hero half + gap + shard half,
                    // then a shard pitch for every step beyond the first.
                    readonly property real offset: ad <= 1
                        ? ad * ((stage.selW + stage.slimW) / 2 + stage.gap)
                        : (stage.selW + stage.slimW) / 2 + stage.gap + (ad - 1) * (stage.slimW + stage.gap)
                    readonly property real carouselW: mix(stage.slimW, stage.selW, lift)
                    readonly property real carouselH: stage.cardH * (ad <= 1
                        ? mix(1, 0.86, ad)
                        : Math.max(0.62, 0.86 - 0.04 * (ad - 1)))

                    z: sel ? 100 : 50 - ad
                    width: mix(carouselW, stage.width, z1)
                    height: mix(carouselH, stage.height, z1)
                    x: mix(stage.width / 2 + Math.sign(d) * offset - carouselW / 2, 0, z1)
                    y: (stage.height - height) / 2 + (1 - appear) * stage.height * 0.22

                    // Far shards dissolve; everything but the hero leaves on apply.
                    readonly property real fade: Math.max(0, Math.min(1, 1.5 - ad * 0.19)) * (sel ? 1 : 1 - stage.zoom)
                    opacity: appear * fade * (img.status === Image.Ready ? 1 : 0)
                    visible: opacity > 0.001

                    // Side shards sit in shadow; hovering lifts it.
                    property real hoverLift: hit.containsMouse ? 1 : 0
                    Behavior on hoverLift { NumberAnimation { duration: 260; easing.type: Easing.OutCubic } }
                    readonly property real veil: (1 - lift) * mix(0.4, 0.08, hoverLift)

                    SequentialAnimation {
                        id: appearAnim
                        PauseAnimation { duration: 60 + Math.round(card.ad) * 55 }
                        NumberAnimation { target: card; property: "appear"; to: 1; duration: 820; easing.type: Easing.OutExpo }
                    }
                    Component.onCompleted: appearAnim.start()

                    // The parallelogram, leaning right, centred on the card's rect.
                    readonly property var outline: [
                        Qt.point(lean, 0), Qt.point(width + lean, 0),
                        Qt.point(width - lean, height), Qt.point(-lean, height),
                        Qt.point(lean, 0)
                    ]

                    // Texture for the shard. fillItem samples it at its native
                    // pixel size, so `cover` (scale to fill the shard's bounding
                    // box) is applied through fillTransform below.
                    Image {
                        id: img
                        visible: false
                        source: shell.fileUrl(card.modelData.thumb)
                        asynchronous: true
                        smooth: true
                        mipmap: true
                        readonly property real cover: implicitWidth > 0
                            ? Math.max((card.width + 2 * card.lean) / implicitWidth, card.height / implicitHeight) : 1
                    }

                    // Soft drop shadow, only under the hero.
                    Shape {
                        anchors.fill: parent
                        opacity: card.lift * (1 - stage.zoom)
                        visible: opacity > 0.01
                        layer.enabled: visible
                        layer.effect: MultiEffect {
                            autoPaddingEnabled: true
                            shadowEnabled: true
                            shadowColor: Qt.rgba(0, 0, 0, 0.75)
                            shadowBlur: 1
                            shadowVerticalOffset: 22
                            blurMax: 64
                        }
                        ShapePath {
                            fillColor: Qt.rgba(0, 0, 0, 0.6)
                            strokeColor: "transparent"
                            PathPolyline { path: card.outline }
                        }
                    }

                    Shape {
                        anchors.fill: parent
                        preferredRendererType: Shape.CurveRenderer

                        ShapePath {
                            strokeColor: "transparent"
                            fillItem: img
                            fillTransform: PlanarTransform.fromAffineMatrix(img.cover, 0, 0, img.cover,
                                (card.width - img.implicitWidth * img.cover) / 2,
                                (card.height - img.implicitHeight * img.cover) / 2)
                            PathPolyline { path: card.outline }
                        }
                        // Shadow veil + a hairline edge that catches the light.
                        ShapePath {
                            fillColor: Qt.rgba(0, 0, 0, card.veil)
                            strokeColor: Qt.rgba(1, 1, 1, (1 - card.z1) * card.mix(0.1 + 0.2 * card.hoverLift, 0.5, card.lift))
                            strokeWidth: card.mix(1, 1.5, card.lift)
                            PathPolyline { path: card.outline }
                        }
                    }

                    MouseArea {
                        id: hit
                        anchors.fill: parent
                        hoverEnabled: true
                        cursorShape: Qt.PointingHandCursor
                        onClicked: card.sel ? stage.apply() : stage.jump(card.index)
                    }
                }
            }

            // ---- directional switcher --------------------------------------
            component Chevron: Item {
                id: chev
                property int dir: 1
                property real nudge: 0
                width: 54; height: 54
                opacity: stage.intro * (stage.applying ? 0 : 1)
                Behavior on opacity { NumberAnimation { duration: 300 } }
                z: 200

                function kick() { kickAnim.restart(); }

                SequentialAnimation {
                    id: kickAnim
                    NumberAnimation { target: chev; property: "nudge"; to: 1; duration: 90; easing.type: Easing.OutCubic }
                    NumberAnimation { target: chev; property: "nudge"; to: 0; duration: 420; easing.type: Easing.OutBack }
                }

                transform: Translate { x: chev.nudge * chev.dir * 7 }

                Rectangle {
                    anchors.fill: parent
                    radius: width / 2
                    color: Qt.rgba(1, 1, 1, chevHit.pressed ? 0.2 : chevHit.containsMouse ? 0.13 : 0.06 + chev.nudge * 0.1)
                    border.color: Qt.rgba(1, 1, 1, 0.2 + chev.nudge * 0.3)
                    border.width: 1
                    Behavior on color { ColorAnimation { duration: 150 } }
                }

                Shape {
                    anchors.centerIn: parent
                    width: 12; height: 20
                    preferredRendererType: Shape.CurveRenderer
                    ShapePath {
                        strokeColor: Qt.rgba(1, 1, 1, 0.9)
                        strokeWidth: 2
                        fillColor: "transparent"
                        capStyle: ShapePath.RoundCap
                        joinStyle: ShapePath.RoundJoin
                        PathPolyline {
                            path: chev.dir < 0
                                ? [Qt.point(10, 1), Qt.point(2, 10), Qt.point(10, 19)]
                                : [Qt.point(2, 1), Qt.point(10, 10), Qt.point(2, 19)]
                        }
                    }
                }

                MouseArea {
                    id: chevHit
                    anchors.fill: parent
                    hoverEnabled: true
                    cursorShape: Qt.PointingHandCursor
                    onClicked: stage.step(chev.dir)
                }
            }

            // ---- Japanese mode's heading: "wallpaper", and which one this is
            // of how many: 第三景　全八十四景 ("view 3 of 84") --------------------
            Column {
                visible: shell.jp
                anchors.top: parent.top
                anchors.topMargin: stage.height * 0.065
                anchors.horizontalCenter: parent.horizontalCenter
                spacing: stage.height * 0.008
                opacity: stage.intro * (stage.applying ? 0 : 1)
                Behavior on opacity { NumberAnimation { duration: 300 } }
                Text {
                    anchors.horizontalCenter: parent.horizontalCenter
                    text: "壁紙"
                    font.family: "Dela Gothic One"
                    font.pixelSize: stage.height * 0.062
                    font.letterSpacing: stage.height * 0.0074
                    color: Qt.rgba(1, 1, 1, 0.94)
                }
                Text {
                    anchors.horizontalCenter: parent.horizontalCenter
                    text: `第${shell.kanji(stage.current + 1)}景　全${shell.kanji(stage.count)}景`
                    font.family: "Noto Sans CJK JP"
                    font.pixelSize: stage.height * 0.0145
                    font.letterSpacing: stage.height * 0.002
                    font.weight: Font.Bold
                    color: Qt.rgba(1, 1, 1, 0.7)
                }
            }

            Chevron {
                id: leftChevron
                dir: -1
                anchors.verticalCenter: parent.verticalCenter
                anchors.left: parent.left
                anchors.leftMargin: 40
            }

            Chevron {
                id: rightChevron
                dir: 1
                anchors.verticalCenter: parent.verticalCenter
                anchors.right: parent.right
                anchors.rightMargin: 40
            }
        }
    }
}
