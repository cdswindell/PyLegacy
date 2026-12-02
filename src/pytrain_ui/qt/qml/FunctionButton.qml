import QtQuick
import QtQuick.Controls
import QtQuick.Layouts

Control {
    id: root

    property string text: ""
    property string displayLabel: text
    property int labelChevron: 0
    property string gaugeLabel: ""
    readonly property bool showGauge: gaugeLabel.length > 0
    property int gaugeLevel: -1
    property url iconSource: ""
    property string trialIcon: ""
    property bool auxFace: false
    property bool steelFace: false
    property bool largeLabel: false
    property int labelSideInset: 0
    readonly property int largeLabelSize: font.pixelSize + 6
    property string subtitle: ""
    readonly property bool trialFace: steelFace || auxFace || largeLabel || trialIcon !== "" || speedFace
    readonly property bool neutralFace: steelFace || auxFace || largeLabel || /^(power|smoke|coupler|crane|car-(car-lights|freight))-/.test(trialIcon)
    readonly property string detailedIcon: /^(crew$|roll$|crane-|speaker-|car-|panto-|horn$|whistle$|let-off$|water-inject$)/.test(trialIcon)
        ? trialIcon + "-relief.png" : ({
        volume: "speaker-up-relief.png",
        "volume-down": "speaker-down-relief.png",
        "rpm-up": "speaker-up-relief.png",
        "rpm-down": "speaker-down-relief.png",
        "coupler-front": "front-coupler-relief.png",
        "coupler-rear": "rear-coupler-relief.png"
    })[trialIcon] || ""
    readonly property bool speedFace: speedChevrons > 0 || trialIcon === "boost" || trialIcon === "brake"
    property int speedChevrons: 0
    property bool stopSign: false
    property string octagonLabel: "STOP"
    property string iconGlyph: ""
    property bool showRepeatDecorator: false
    property color faceAccent: "transparent"
    property bool selected: false
    property bool compact: false
    property bool stacked: false
    property bool wrapLabel: false
    property bool breakLongWords: false
    property bool fitLabelWidth: false
    property int minimumLabelPixelSize: 10
    property bool wideArtwork: false
    property int iconSize: compact ? 30 : 42
    property bool deferForHold: false
    property bool additionalHoldAction: false
    property string holdHint: ""
    property int holdThreshold: 1000
    property real holdWarningFraction: 1
    property bool repeatWhileHeld: false
    property int repeatInterval: 250
    property color normalColor: "#303640"
    property color selectedColor: "#176fa8"
    property color pressedColor: "#5c9fc6"
    property color textColor: "#f5f7fa"
    property bool holdTriggered: false
    property bool interactionCanceled: false
    function cancelInteraction() {
        interactionCanceled = true
        holdTimer.stop()
        pressFlash.stop()
        pressGuard.cancel()
    }
    onVisibleChanged: if (!visible) cancelInteraction()
    onEnabledChanged: if (!enabled) cancelInteraction()
    readonly property bool pressed: tapHandler.pressed && !interactionCanceled
    readonly property bool visualPressed: pressed || pressFlash.running

    ToolTip.text: holdHint
    ToolTip.delay: 500
    ToolTip.visible: root.enabled && root.pressed && root.holdHint.length > 0 && !root.holdTriggered

    ScrollPressGuard {
        id: pressGuard
        control: root
        onActivated: root.clicked()
    }
    Timer { id: pressFlash; interval: 140 }
    onClicked: pressFlash.restart()

    signal clicked()
    signal held()

    implicitHeight: compact ? 44 : 58
    font.pixelSize: compact ? 12 : 14
    font.bold: true
    focusPolicy: Qt.StrongFocus
    topPadding: padding + Math.min(8, height / 10)
    bottomPadding: (root.captionOnBevel ? 0 : padding) + root.lowerBevelHeight + 2
    leftPadding: padding + 8
    rightPadding: leftPadding

    readonly property bool hasFaceArtwork: trialIcon !== "" || iconGlyph !== "" || stopSign
        || iconSource.toString().length > 0 || showGauge || speedChevrons > 0
    readonly property bool captionOnBevel: hasFaceArtwork && stacked && labelChevron === 0 && !auxFace
    FontMetrics { id: captionMetrics; font: root.font }
    property real captionBandHeight: 0
    readonly property int bevelCaptionLines: wrapLabel && /\s/.test(displayLabel) ? 2 : 1
    readonly property real lowerBevelHeight: captionOnBevel
        ? captionBandHeight > 0 ? captionBandHeight
            : Math.min(height * 0.48, Math.max(height * 0.28, Math.ceil(captionMetrics.height) * bevelCaptionLines + 12))
        : Math.min(30, height * 0.28)
    readonly property real iconOpacity: enabled ? 1 : 0.5

    contentItem: GridLayout {
        transform: Translate { y: root.visualPressed ? 3 : 0 }
        columns: root.stacked ? 1 : 2
        rowSpacing: 4
        columnSpacing: root.compact ? 5 : 8

        Rectangle {
            Layout.preferredWidth: root.iconSize
            Layout.preferredHeight: root.iconSize
            Layout.alignment: Qt.AlignCenter
            visible: !root.trialFace && root.iconSource.toString().length > 0
            opacity: root.iconOpacity
            radius: root.compact ? 4 : 6
            color: "#e8ebef"
            border.width: 1
            border.color: "#c6cbd2"

            Image {
                anchors.fill: parent
                anchors.margins: root.compact ? 2 : 3
                source: root.iconSource
                fillMode: Image.PreserveAspectFit
                smooth: true
            }
        }

        Image {
            visible: root.detailedIcon !== ""
            source: visible ? Qt.resolvedUrl(root.detailedIcon) : ""
            opacity: root.iconOpacity
            Layout.alignment: Qt.AlignCenter
            Layout.preferredWidth: root.wideArtwork ? Math.min(root.availableWidth, 112)
                                                     : Math.min(root.iconSize, root.availableWidth)
            Layout.preferredHeight: root.wideArtwork
                                    ? Math.min(Layout.preferredWidth * 80 / 148,
                                               Math.max(root.iconSize, root.availableHeight - root.font.pixelSize - 5))
                                    : Layout.preferredWidth
            fillMode: Image.PreserveAspectFit
            transform: Translate { y: root.visualPressed ? 2 : 0 }
        }

        PowerIcon {
            visible: root.trialIcon === "power-on" || root.trialIcon === "power-off"
            powerOn: root.trialIcon === "power-on"
            depressed: root.visualPressed
            opacity: root.iconOpacity
            Layout.alignment: Qt.AlignCenter
            Layout.preferredWidth: Math.min(root.iconSize, root.availableWidth)
            Layout.preferredHeight: Layout.preferredWidth
        }

        Canvas {
            id: trialArtwork
            readonly property bool raisedIcon: root.trialIcon !== "clack"

            visible: root.trialIcon !== "" && root.detailedIcon === ""
                && root.trialIcon !== "power-on" && root.trialIcon !== "power-off"
            transform: [
                Translate { y: trialArtwork.raisedIcon && root.visualPressed ? 2 : 0 }
            ]
            opacity: root.iconOpacity
            Layout.alignment: Qt.AlignCenter
            Layout.preferredWidth: Math.min(root.iconSize, root.availableWidth)
            Layout.preferredHeight: Layout.preferredWidth
            onWidthChanged: requestPaint()
            onHeightChanged: requestPaint()
            onVisibleChanged: requestPaint()
            Connections {
                target: root
                function onTrialIconChanged() { trialArtwork.requestPaint() }
            }
            onPaint: {
                const ctx = getContext("2d")
                ctx.reset()
                ctx.clearRect(0, 0, width, height)
                ctx.scale(width / 64, height / 64)
                ctx.fillStyle = "#ffffff"
                ctx.strokeStyle = ctx.fillStyle
                if (raisedIcon) {
                    const relief = ctx.createLinearGradient(10, 7, 51, 58)
                    const bell = root.trialIcon === "bell"
                    relief.addColorStop(0, "#ffffff")
                    relief.addColorStop(0.37, "#f7faff")
                    relief.addColorStop(0.75, "#e7edf4")
                    relief.addColorStop(1, "#dce4ec")
                    ctx.fillStyle = relief
                    ctx.strokeStyle = relief
                    ctx.shadowColor = bell ? "rgba(18, 27, 36, 0.7)" : "rgba(11, 19, 28, 0.85)"
                    ctx.shadowOffsetX = bell ? 1 : 2
                    ctx.shadowOffsetY = bell ? 2 : 3
                    ctx.shadowBlur = 2
                }
                ctx.lineWidth = 4
                ctx.lineCap = "round"
                ctx.lineJoin = "round"

                function polygon(points) {
                    ctx.beginPath()
                    ctx.moveTo(points[0][0], points[0][1])
                    for (const point of points.slice(1))
                        ctx.lineTo(point[0], point[1])
                    ctx.closePath()
                    ctx.fill()
                }

                function line(points) {
                    ctx.beginPath()
                    ctx.moveTo(points[0][0], points[0][1])
                    for (const point of points.slice(1))
                        ctx.lineTo(point[0], point[1])
                    ctx.stroke()
                }

                function plume(x, y, scale) {
                    ctx.save()
                    ctx.translate(x, y)
                    ctx.scale(scale, scale)
                    ctx.beginPath()
                    ctx.moveTo(-2, 0)
                    ctx.bezierCurveTo(-8, -4, -7, -10, -2, -12)
                    ctx.bezierCurveTo(-3, -18, 3, -23, 8, -21)
                    ctx.bezierCurveTo(16, -22, 18, -12, 12, -9)
                    ctx.bezierCurveTo(10, -5, 6, -4, 3, -5)
                    ctx.quadraticCurveTo(3, -1, -2, 0)
                    ctx.fill()
                    ctx.restore()
                }

                switch (root.trialIcon) {
                case "tower":
                    polygon([[13, 17], [51, 17], [46, 34], [18, 34]])
                    ctx.save()
                    ctx.shadowColor = "rgba(11, 19, 28, 0.35)"
                    ctx.shadowOffsetX = 0
                    ctx.shadowOffsetY = 1
                    ctx.shadowBlur = 1
                    line([[24, 34], [17, 57], [47, 57], [40, 34]])
                    line([[23, 36], [45, 56]])
                    line([[41, 36], [19, 56]])
                    ctx.restore()
                    line([[22, 12], [42, 12]])
                    line([[32, 6], [32, 12]])
                    for (let x = 21; x <= 39; x += 9)
                        ctx.clearRect(x, 22, 5, 5)
                    break
                case "smoke-steam-up":
                case "smoke-steam-down":
                case "smoke-diesel-up":
                case "smoke-diesel-down": {
                    ctx.fillRect(24, 34, 16, 19)
                    ctx.beginPath()
                    ctx.ellipse(19, 29, 26, 10)
                    ctx.fill()
                    if (root.trialIcon.startsWith("smoke-diesel-")) {
                        line([[9, 54], [55, 54]])
                    } else {
                        ctx.beginPath()
                        ctx.moveTo(8, 60)
                        ctx.quadraticCurveTo(32, 44, 56, 60)
                        ctx.stroke()
                    }
                    ctx.clearRect(23, 33, 18, 2)
                    if (root.trialIcon.endsWith("-up"))
                        plume(32, 27, 1)
                    break
                }
                case "bell":
                    ctx.beginPath()
                    ctx.moveTo(10, 46)
                    ctx.bezierCurveTo(20, 37, 16, 20, 25, 15)
                    ctx.quadraticCurveTo(32, 10, 39, 15)
                    ctx.bezierCurveTo(48, 20, 44, 37, 54, 46)
                    ctx.quadraticCurveTo(57, 51, 50, 51)
                    ctx.lineTo(14, 51)
                    ctx.quadraticCurveTo(7, 51, 10, 46)
                    ctx.fill()
                    ctx.beginPath()
                    ctx.arc(32, 53, 6, 0, Math.PI)
                    ctx.fill()
                    break
                case "clack":
                    ctx.beginPath()
                    ctx.arc(32, 29, 20, 0, 2 * Math.PI)
                    ctx.stroke()
                    for (let spoke = 0; spoke < 8; ++spoke) {
                        const angle = spoke * Math.PI / 4
                        ctx.beginPath()
                        ctx.moveTo(32, 29)
                        ctx.lineTo(32 + 19 * Math.cos(angle), 29 + 19 * Math.sin(angle))
                        ctx.stroke()
                    }
                    ctx.fillRect(4, 51, 24, 5)
                    ctx.fillRect(36, 51, 24, 5)
                    break
                case "numeric-down":
                    ctx.translate(64, 64)
                    ctx.rotate(Math.PI)
                    // Fall through to the shared thin arrow.
                case "numeric-up":
                    ctx.lineWidth = 5
                    line([[32, 56], [32, 8]])
                    line([[15, 25], [32, 8], [49, 25]])
                    break
                case "brake":
                    ctx.translate(64, 64)
                    ctx.rotate(Math.PI)
                    // Fall through to the shared arrow.
                case "boost":
                    polygon([[32, 5], [57, 32], [42, 32], [42, 58], [22, 58], [22, 32], [7, 32]])
                    break
                }
            }
        }

        Label {
            visible: root.iconGlyph.length > 0
            Layout.preferredHeight: root.iconSize
            Layout.alignment: Qt.AlignCenter
            verticalAlignment: Text.AlignVCenter
            opacity: root.iconOpacity
            text: root.iconGlyph
            color: "white"
            font.pixelSize: root.iconSize
            font.bold: true
        }

        Canvas {
            visible: root.stopSign
            opacity: root.iconOpacity
            Layout.alignment: Qt.AlignCenter
            Layout.preferredWidth: root.iconSize
            Layout.preferredHeight: root.iconSize

            onPaint: {
                const context = getContext("2d")
                context.clearRect(0, 0, width, height)
                const edge = width - 2
                const cut = width * 0.30
                context.beginPath()
                context.moveTo(cut, 2)
                context.lineTo(width - cut, 2)
                context.lineTo(edge, cut)
                context.lineTo(edge, height - cut)
                context.lineTo(width - cut, height - 2)
                context.lineTo(cut, height - 2)
                context.lineTo(2, height - cut)
                context.lineTo(2, cut)
                context.closePath()
                context.fillStyle = root.octagonLabel === "STOP" ? "#b51f2a" : "#101010"
                context.strokeStyle = "#ffffff"
                context.lineWidth = 2
                context.fill()
                context.stroke()
            }

            Text {
                anchors.centerIn: parent
                text: root.octagonLabel
                color: "#ffffff"
                font.pixelSize: Math.max(1, Math.round(root.iconSize * (root.octagonLabel === "STOP" ? 0.25 : 0.46)))
                font.bold: true
            }
        }

        LevelGauge {
            visible: root.showGauge
            opacity: root.iconOpacity
            Layout.alignment: Qt.AlignCenter
            Layout.preferredWidth: root.iconSize
            Layout.preferredHeight: root.iconSize
            level: root.gaugeLevel
            label: root.gaugeLabel
        }

        SpeedChevrons {
            Layout.alignment: Qt.AlignCenter
            count: root.speedChevrons
            ink: "#ffffff"
            opacity: root.iconOpacity
        }

        BevelCaption {
            Layout.fillWidth: true
            Layout.minimumWidth: 0
            Layout.alignment: Qt.AlignCenter
            visible: !root.captionOnBevel && root.labelChevron === 0 && !root.auxFace
            objectName: root.captionOnBevel ? "" : "functionButtonLabel"
            depressed: root.visualPressed
            text: root.displayLabel
            wrapMode: root.wrapLabel ? (root.breakLongWords ? Text.Wrap : Text.WordWrap) : Text.NoWrap
            Layout.leftMargin: root.labelSideInset
            Layout.rightMargin: root.labelSideInset
            fontSizeMode: root.fitLabelWidth ? Text.HorizontalFit : Text.FixedSize
            minimumPixelSize: root.minimumLabelPixelSize
            color: root.enabled ? (root.trialFace ? "#ffffff" : root.textColor) : "#858c96"
            font: root.largeLabel ? Qt.font({family: root.font.family, pixelSize: root.largeLabelSize, bold: root.font.bold}) : root.font
            horizontalAlignment: Text.AlignHCenter
            verticalAlignment: Text.AlignVCenter
            elide: Text.ElideRight
        }

        Column {
            visible: root.auxFace
            Layout.fillWidth: true
            Layout.alignment: Qt.AlignCenter
            spacing: 2
            transform: Translate { y: root.visualPressed ? 2 : 0 }

            BevelCaption {
                depressed: root.visualPressed
                width: parent.width
                text: root.displayLabel
                color: root.enabled ? "#ffffff" : "#858c96"
                font.pixelSize: root.largeLabelSize
                font.bold: root.font.bold
                horizontalAlignment: Text.AlignHCenter
            }

            BevelCaption {
                depressed: root.visualPressed
                width: parent.width
                text: root.subtitle || " "
                color: root.enabled ? "#ffffff" : "#858c96"
                font.pixelSize: Math.max(11, root.font.pixelSize - 2)
                horizontalAlignment: Text.AlignHCenter
                elide: Text.ElideRight
            }
        }

        Item {
            visible: root.labelChevron !== 0
            Layout.fillWidth: true
            Layout.alignment: Qt.AlignCenter
            implicitHeight: smokeLabel.implicitHeight

            Row {
                anchors.centerIn: parent
                height: smokeLabel.height
                spacing: 4
                layoutDirection: root.labelChevron < 0 ? Qt.LeftToRight : Qt.RightToLeft

                FontMetrics {
                    id: labelMetrics
                    font: smokeLabel.font
                }

                Canvas {
                    width: Math.ceil(labelMetrics.capitalHeight * 0.65) + 2
                    height: Math.ceil(labelMetrics.capitalHeight) + 2
                    // Align the drawing to the ink above the label baseline.
                    y: smokeLabel.y + smokeLabel.baselineOffset - (labelMetrics.capitalHeight + height) / 2
                    onPaint: {
                        const context = getContext("2d")
                        const pointsLeft = root.labelChevron < 0
                        const edge = pointsLeft ? width - 2 : 2
                        const point = pointsLeft ? 2 : width - 2
                        context.clearRect(0, 0, width, height)
                        context.strokeStyle = smokeLabel.color
                        context.lineWidth = Math.max(2, labelMetrics.capitalHeight * 0.2)
                        context.lineJoin = "round"
                        context.beginPath()
                        context.moveTo(edge, 2)
                        context.lineTo(point, height / 2)
                        context.lineTo(edge, height - 2)
                        context.stroke()
                    }
                }

                BevelCaption {
                    id: smokeLabel
                    depressed: root.visualPressed
                    anchors.verticalCenter: parent.verticalCenter
                    text: root.displayLabel
                    color: root.enabled ? (root.trialFace ? "#ffffff" : root.textColor) : "#858c96"
                    font: root.font
                }
            }
        }
    }

    BevelCaption {
        objectName: root.captionOnBevel ? "functionButtonLabel" : ""
        visible: root.captionOnBevel
        anchors.left: parent.left
        anchors.right: parent.right
        anchors.bottom: parent.bottom
        anchors.leftMargin: root.labelSideInset + 8
        anchors.rightMargin: anchors.leftMargin
        anchors.bottomMargin: 5
        height: Math.max(0,root.lowerBevelHeight - 10)
        text: root.displayLabel
        font: root.font
        color: root.enabled ? root.textColor : "#858c96"
        depressed: root.visualPressed
        wrapMode: root.wrapLabel ? Text.WordWrap : Text.NoWrap
        maximumLineCount: 2
        fontSizeMode: Text.Fit
        minimumPixelSize: root.minimumLabelPixelSize
        elide: Text.ElideRight
    }

    background: Rectangle {
        radius: root.compact ? 7 : 9
        color: root.trialFace ? "#17232d" : !root.enabled ? "#242930"
            : root.visualPressed ? ((root.deferForHold || root.repeatWhileHeld) ? root.pressedColor : Qt.darker(root.pressedColor, 1.45))
            : root.selected ? root.selectedColor : root.normalColor
        border.width: 1
        border.color: root.selected ? "#78c9ff" : "#626b78"

        ButtonFace {
            captionHeight: root.lowerBevelHeight
            anchors.fill: parent
            depressed: root.visualPressed
            selected: root.selected
            focused: root.activeFocus
            accent: root.faceAccent
        }

        Item {
            visible: !root.steelFace && (root.additionalHoldAction || root.showRepeatDecorator
                     || (root.trialFace && (root.deferForHold || root.repeatWhileHeld)))
            anchors.top: parent.top
            anchors.right: parent.right
            anchors.margins: 7
            width: 17
            height: 16
            opacity: root.iconOpacity

            Repeater {
                model: root.deferForHold && !root.additionalHoldAction ? 2 : 0
                Rectangle {
                    required property int index
                    x: index * 4
                    y: (1 - index) * 4
                    width: 12
                    height: 10
                    radius: 1
                    color: "transparent"
                    border.color: "#ffffff"
                    border.width: 1
                }
            }

            Text {
                visible: root.additionalHoldAction || !root.deferForHold
                anchors.centerIn: parent
                text: root.additionalHoldAction ? "+" : "↻"
                color: "#ffffff"
                font.pixelSize: 18
            }
        }

        Rectangle {
            visible: root.deferForHold && root.pressed && !root.holdTriggered
            anchors.left: parent.left
            anchors.bottom: parent.bottom
            height: 5
            readonly property real fraction: Math.min(1, holdProgress.elapsed / Math.max(1, root.holdThreshold))
            width: parent.width * fraction
            color: root.holdWarningFraction < 1 && fraction >= root.holdWarningFraction ? "#ffc15a" : "#78c9ff"
            radius: 2
        }
    }

    Timer {
        id: holdTimer
        interval: root.holdThreshold
        repeat: false
        onTriggered: {
            if (!root.interactionCanceled && root.enabled && root.visible && tapHandler.pressed && root.deferForHold) {
                root.holdTriggered = true
                root.held()
            }
        }
    }

    Timer {
        id: holdProgress
        property int elapsed: 0
        interval: 25
        repeat: true
        running: !root.interactionCanceled && root.visible && root.enabled && root.deferForHold && tapHandler.pressed && !root.holdTriggered
        onTriggered: elapsed += interval
        onRunningChanged: if (!running) elapsed = 0
    }

    Timer {
        interval: root.repeatInterval
        repeat: true
        running: !root.interactionCanceled && root.visible && root.enabled && root.repeatWhileHeld && !root.deferForHold && pressGuard.committed && tapHandler.pressed
        onTriggered: root.clicked()
    }

    TapHandler {
        id: tapHandler
        enabled: root.enabled
        acceptedButtons: Qt.LeftButton
        gesturePolicy: TapHandler.DragThreshold
        onTapped: {
            if (root.interactionCanceled)
                return
            if (root.deferForHold) {
                if (!root.holdTriggered)
                    root.clicked()
            } else {
                pressGuard.commit()
            }
        }
        onCanceled: root.cancelInteraction()
        onPressedChanged: {
            if (pressed) {
                root.interactionCanceled = false
                root.holdTriggered = false
                if (root.deferForHold) {
                    pressGuard.prepare()
                    holdTimer.restart()
                } else {
                    pressGuard.begin()
                }
            } else {
                holdTimer.stop()
                pressGuard.finish()
            }
        }
    }

    Keys.onPressed: function(event) {
        if (!root.enabled || event.isAutoRepeat)
            return
        if (event.key === Qt.Key_Space || event.key === Qt.Key_Return || event.key === Qt.Key_Enter) {
            root.clicked()
            event.accepted = true
        }
    }
}
