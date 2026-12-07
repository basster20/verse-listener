import QtQuick

/*
 * Shared button used throughout the VSL interface.
 *
 * VSL geometry:
 *   base    rounded-[12px] h-[36px] font-medium text-[12px]
 *           tracking-[-0.36px] leading-none, 16 px icon slot
 *   primary gap-[10px] px-[16px] light-50 text, 1 px brand-250 border,
 *           brand-300 -> brand-400 gradient, hover/active brightness
 *   soft    gap-[8px] px-[16px], dark-200 fill (-> VSL surface1), NO border,
 *           hover dark-250 (surface2), active dark-300 (surface3)
 *   ghost   gap-[8px] px-[8px] transparent, hover dark-200, active dark-250
 *   danger  gap-[10px] px-[16px], #ff4848 border, #dd2121 -> #a31515 fill
 *
 * Every variant uses the flat VSL treatment. The soft variants have no border
 * at rest, which keeps them visually distinct from the primary variant.
 *
 * N-1.16 redesign: the primary gradient is gone (one flat accent), presses
 * scale the surface by Design.pressScale, and every state change uses the
 * shared Design.motion* timings.
 */
Item {
    id: root

    property string label: ""
    property string icon: ""
    property string variant: "soft"
    property bool compact: false
    property bool enabled: true
    property int iconSize: Math.round(16 * Design.uiScale)

    signal clicked()

    implicitHeight: Math.round((root.compact ? 32 : 36) * Design.uiScale)
    implicitWidth: content.implicitWidth
                   + Math.round((root.variant === "ghost" ? 16 : root.compact ? 24 : 32) * Design.uiScale)
    opacity: enabled ? 1 : 0.5
    Behavior on opacity { NumberAnimation { duration: Design.motionBase; easing.type: Easing.OutCubic } }
    activeFocusOnTab: true

    readonly property bool hovered: area.containsMouse && enabled
    readonly property bool pressed: area.pressed && enabled
    readonly property bool primary: variant === "primary"
    readonly property bool danger: variant === "danger"
    readonly property bool ghost: variant === "ghost"

    Keys.onReturnPressed: if (enabled) root.clicked()
    Keys.onEnterPressed: if (enabled) root.clicked()
    Keys.onSpacePressed: if (enabled) root.clicked()

    // N-1.16: keyboard focus is a soft 2 px ring outside the button, so it
    // never changes the button's own border or size.
    Rectangle {
        anchors.fill: background
        anchors.margins: -3
        radius: background.radius + 3
        color: "transparent"
        border.width: 2
        border.color: Design.focusRing
        opacity: root.activeFocus ? 0.85 : 0
        scale: background.scale
        Behavior on opacity { NumberAnimation { duration: Design.motionBase; easing.type: Easing.OutCubic } }
    }

    Rectangle {
        id: background

        anchors.fill: parent
        radius: Design.radiusControl + 1
        // Flat surfaces: soft/ghost carry no border at rest; danger keeps its
        // hairline so it never reads as a neutral action.
        border.width: root.danger ? 1 : 0
        border.color: root.danger ? Design.dangerBorder : "transparent"
        color: {
            if (root.danger)
                return root.pressed ? Qt.darker(Design.dangerBg, 1.2)
                     : root.hovered ? Design.dangerHover : Design.dangerBg
            if (root.primary)
                return root.pressed ? Design.accentPress
                     : root.hovered ? Qt.lighter(Design.accent, 1.08)
                     : Design.accent
            if (root.ghost)
                return root.pressed ? Design.surface2
                     : root.hovered ? Design.surface1 : "transparent"
            return root.pressed ? Design.surface3
                 : root.hovered ? Design.surface2 : Design.surface1
        }
        scale: root.pressed ? Design.pressScale : 1

        Behavior on color { ColorAnimation { duration: Design.motionFast; easing.type: Easing.OutCubic } }
        Behavior on scale { NumberAnimation { duration: Design.motionFast; easing.type: Easing.OutCubic } }
    }

    Row {
        id: content
        anchors.centerIn: parent
        scale: background.scale
        spacing: root.primary || root.danger ? 10 : 8

        Icon {
            visible: root.icon !== ""
            name: root.icon
            size: root.iconSize
            color: root.primary || root.danger ? "#ffffff"
                 : (root.enabled ? Design.textPrimary : Design.textDisabled)
            anchors.verticalCenter: parent.verticalCenter
        }

        Text {
            anchors.verticalCenter: parent.verticalCenter
            text: root.label
            color: root.primary || root.danger ? "#ffffff"
                 : (root.enabled ? Design.textPrimary : Design.textDisabled)
            font.family: Design.uiFamily
            font.pixelSize: Design.fontLabel
            font.weight: Font.Medium
            font.letterSpacing: -0.36 * Design.trackingScale
            visible: text !== ""
        }
    }

    MouseArea {
        id: area
        anchors.fill: parent
        hoverEnabled: true
        enabled: root.enabled
        cursorShape: root.enabled ? Qt.PointingHandCursor : Qt.ArrowCursor
        onClicked: {
            root.forceActiveFocus()
            root.clicked()
        }
    }
}
