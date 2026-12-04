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
 */
Item {
    id: root

    property string label: ""
    property string icon: ""
    property string variant: "soft"
    property bool compact: false
    property bool enabled: true
    property int iconSize: 16

    signal clicked()

    implicitHeight: root.compact ? 32 : 36
    implicitWidth: content.implicitWidth
                   + (root.variant === "ghost" ? 16 : root.compact ? 24 : 32)
    opacity: enabled ? 1 : 0.5
    activeFocusOnTab: true

    readonly property bool hovered: area.containsMouse && enabled
    readonly property bool pressed: area.pressed && enabled
    readonly property bool primary: variant === "primary"
    readonly property bool danger: variant === "danger"
    readonly property bool ghost: variant === "ghost"

    Keys.onReturnPressed: if (enabled) root.clicked()
    Keys.onEnterPressed: if (enabled) root.clicked()
    Keys.onSpacePressed: if (enabled) root.clicked()

    Rectangle {
        id: background

        anchors.fill: parent
        radius: 12
        // VSL soft/ghost variants carry no border at rest; the primary
        // and danger variants keep the brand/danger hairline.
        border.width: root.primary || root.danger || root.activeFocus ? 1 : 0
        border.color: root.activeFocus ? Design.focusRing
                      : root.primary ? Design.accent
                      : root.danger ? Design.dangerBorder
                      : "transparent"
        color: {
            if (root.danger)
                return root.pressed ? Qt.darker(Design.dangerBg, 1.2)
                     : root.hovered ? Design.dangerHover : Design.dangerBg
            if (root.primary)
                return root.pressed ? Qt.darker(Design.accentPress, 1.06)
                     : root.hovered ? Qt.lighter(Design.accent, 1.06)
                     : Design.accent
            if (root.ghost)
                return root.pressed ? Design.surface3
                     : root.hovered ? Design.surface1 : "transparent"
            return root.pressed ? Design.surface3
                 : root.hovered ? Design.surface2 : Design.surface1
        }

        // VSL primary gradient: brand-300 -> brand-400.
        gradient: root.primary && root.enabled ? primaryGradient : null

        Behavior on color { ColorAnimation { duration: 150; easing.type: Easing.OutCubic } }
    }

    Gradient {
        id: primaryGradient
        GradientStop { position: 0; color: root.pressed ? Design.accentPress : Design.accent }
        GradientStop { position: 1; color: Qt.darker(Design.accentPress, 1.05) }
    }

    Row {
        id: content
        anchors.centerIn: parent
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
            font.pixelSize: 12
            font.weight: Font.Medium
            font.letterSpacing: -0.36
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
