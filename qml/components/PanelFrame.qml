import QtQuick
import QtQuick.Controls

/*
 * Shared workspace panel used by VSL:
 *
 *   "flex h-full min-h-0 flex-col rounded-[4px] bg-[var(--dark-150)]
 *    border border-solid border-[var(--dark-250)]"
 *   header: "flex h-[57px] items-center justify-between border-b
 *            border-[var(--dark-250)] px-[16px]"
 *   title:  "text-[14px] font-medium tracking-[-0.42px] leading-none"
 *
 * So the VSL surface is flat: one background, one 1 px boundary, a 4 px
 * corner radius and no shadow, gradient or top highlight. VSL used to stack a
 * shadow, a vertical gradient and an inner highlight on every panel; those were
 * invented depth that the VSL shell does not have, and they made nested
 * panels muddy at 125% display scaling.
 *
 * Colours stay palette tokens, so all five themes share the geometry.
 */
Rectangle {
    id: root

    property string title: ""
    property bool showHeader: true
    property bool showFooter: false
    property int headerHeight: Design.panelHeaderHeight
    // VSL panels do not all share one header height: the transcript and
    // Main Output headers are 57 px, Recent detections and Queue are 54 px
    // (py-[20px] around a 14 px title) and Preview is 47 px. The inset is
    // subtracted so Compact keeps scaling every header down by the same step.
    property int headerInset: 0
    readonly property int resolvedHeaderHeight: Math.max(36, headerHeight - headerInset)
    property int footerHeight: Design.panelFooterHeight
    property int padding: Design.panelPadding

    default property alias body: bodyItem.data
    property alias headerRight: rightSlot.data
    // Slot immediately right of the panel title, matching the VSL
    // `gap-[8px]` title row (used by the transcript level meter).
    property alias headerAfterTitle: afterTitleSlot.data
    property alias footer: footerSlot.data

    // N-1.16 empty state: a quiet icon, one line and an optional hint, shown
    // only while `empty` is true.  It never shows Scripture or sample content.
    property bool empty: false
    property string emptyIcon: ""
    property string emptyTitle: ""
    property string emptyHint: ""

    color: Design.bgPanel
    radius: Design.radiusPanel
    border.width: 1
    border.color: Design.borderSubtle
    clip: true

    Behavior on color { ColorAnimation { duration: Design.motionBase; easing.type: Easing.OutCubic } }
    Behavior on border.color { ColorAnimation { duration: Design.motionBase; easing.type: Easing.OutCubic } }

    // The colour theme's pattern under the panel's content (Appearance ->
    // Theme pattern). Nested surfaces such as lists, inputs and the program
    // monitor are opaque and stay clean.
    PatternBackdrop {
        surfaceRadius: root.radius
    }

    Item {
        id: header

        width: parent.width
        height: root.showHeader ? root.resolvedHeaderHeight : 0
        visible: root.showHeader

        Rectangle {
            anchors.bottom: parent.bottom
            anchors.left: parent.left
            anchors.right: parent.right
            anchors.leftMargin: 1
            anchors.rightMargin: 1
            height: 1
            color: Design.borderSubtle
        }

        // VSL title row: `gap-[8px]` between the title and whatever
        // follows it (the transcript level meter). Laid out as one row so the
        // title never binds its own right edge to the slot that follows it.
        Row {
            id: titleRow
            anchors.left: parent.left
            anchors.leftMargin: root.padding
            anchors.verticalCenter: parent.verticalCenter
            // No extra gap before the right slot: at the 1280-logical reference
            // width the VSL header fits the title and its meter exactly,
            // and an invented 8 px reservation truncated "Live transcript".
            width: Math.max(0, header.width - root.padding * 2 - rightSlot.width)
            spacing: 8

            Text {
                id: titleText
                width: Math.min(implicitWidth,
                                Math.max(0, titleRow.width - afterTitleSlot.width
                                         - (afterTitleSlot.width > 0 ? titleRow.spacing : 0)))
                anchors.verticalCenter: parent.verticalCenter
                text: root.title
                color: Design.textPrimary
                // VSL: 14 px, medium, tracking -0.42 px, leading none.
                font.family: Design.uiFamily
                font.pixelSize: Design.fontTitle
                font.weight: Font.DemiBold
                font.letterSpacing: -0.28 * Design.trackingScale
                elide: Text.ElideRight

                MouseArea {
                    id: titleHover
                    anchors.fill: parent
                    acceptedButtons: Qt.NoButton
                    hoverEnabled: true
                }
                ToolTip.visible: titleHover.containsMouse && titleText.truncated
                ToolTip.text: root.title
                ToolTip.delay: 500
            }

            Row {
                id: afterTitleSlot
                anchors.verticalCenter: parent.verticalCenter
                spacing: 8
            }
        }

        Row {
            id: rightSlot
            anchors.right: parent.right
            anchors.rightMargin: root.padding
            anchors.verticalCenter: parent.verticalCenter
            spacing: 8
        }
    }

    Item {
        id: bodyItem

        anchors.top: header.bottom
        anchors.left: parent.left
        anchors.right: parent.right
        anchors.bottom: root.showFooter ? footerArea.top : parent.bottom
        clip: true
    }

    Column {
        id: emptyState
        objectName: "panelEmptyState"
        anchors.centerIn: bodyItem
        // The measure widens with the type so a hint keeps the same line count.
        width: Math.min(bodyItem.width - root.padding * 2, Math.round(300 * Design.uiScale))
        spacing: 8
        visible: opacity > 0
        opacity: root.empty && root.emptyTitle !== "" ? 1 : 0
        scale: root.empty ? 1 : 0.98

        Behavior on opacity { NumberAnimation { duration: Design.motionSlow; easing.type: Easing.OutCubic } }
        Behavior on scale { NumberAnimation { duration: Design.motionSlow; easing.type: Easing.OutCubic } }

        Rectangle {
            visible: root.emptyIcon !== ""
            anchors.horizontalCenter: parent.horizontalCenter
            width: Math.round(36 * Design.uiScale)
            height: Math.round(36 * Design.uiScale)
            radius: width / 2
            color: Design.surface1

            Icon {
                anchors.centerIn: parent
                name: root.emptyIcon
                size: 16
                color: Design.textTertiary
            }
        }

        Text {
            width: parent.width
            horizontalAlignment: Text.AlignHCenter
            text: root.emptyTitle
            color: Design.textSecondary
            font.family: Design.uiFamily
            font.pixelSize: Design.fontLabel + 1
            font.weight: Font.Medium
            wrapMode: Text.WordWrap
        }

        Text {
            visible: text !== ""
            width: parent.width
            horizontalAlignment: Text.AlignHCenter
            text: root.emptyHint
            color: Design.textTertiary
            font.family: Design.uiFamily
            font.pixelSize: Design.captionSize + 1
            lineHeight: 1.35
            wrapMode: Text.WordWrap
        }
    }

    Item {
        id: footerArea

        anchors.left: parent.left
        anchors.right: parent.right
        anchors.bottom: parent.bottom
        height: root.showFooter ? root.footerHeight : 0
        visible: root.showFooter

        Rectangle {
            anchors.top: parent.top
            width: parent.width
            height: 1
            color: Design.borderSubtle
        }

        Item {
            id: footerSlot
            anchors.fill: parent
        }
    }
}
