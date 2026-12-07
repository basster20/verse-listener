import QtQuick
import QtQuick.Window

/*
 * VSL welcome / loading surface.
 *
 * One full-bleed wallpaper covers the viewport without stretching.  The
 * wallpaper is chosen once by App.startupScreen at process start, so resizing or
 * repainting never replaces it.  The text treatment is calculated from the
 * actual lower-left, upper-left and bottom regions of that wallpaper: the screen
 * opens the wallpaper's own contrast decision rather than assuming a fixed
 * white-on-dark design.
 *
 * The VSL identity stays upper-left, the welcome message lower-left, and the
 * small indeterminate loader sits along the bottom.  The scrim is a soft
 * horizontal wash plus a shallow bottom wash, never an opaque panel.
 */
Item {
    id: root
    objectName: "startupOverlay"

    anchors.fill: parent
    visible: opacity > 0
    opacity: App.startup.active ? 1 : 0
    enabled: opacity > 0

    readonly property var startupScreen: App.startupScreen
    readonly property real leftMargin: Math.max(28, Math.min(96, width * 0.045))
    readonly property real bottomMargin: Math.max(26, Math.min(72, height * 0.065))
    readonly property bool compact: height < 800
    readonly property bool lightText: startupScreen.textTone === "light"
    readonly property color fallbackBaseColor: lightText ? "#17120F" : "#F3EDE3"
    readonly property int headlineSize: Math.round(
        Math.max(32, Math.min(70, height * 0.064))
    )
    readonly property int supportingSize: Math.round(
        Math.max(15, Math.min(20, height * 0.018))
    )

    Behavior on opacity { NumberAnimation { duration: 280; easing.type: Easing.OutCubic } }

    // Measured, not estimated: the loading surface reports when it has actually
    // faded out after a real READY, so startup timing is observable.
    onOpacityChanged: if (opacity === 0) App.startup.markOverlayHidden()

    // The fallback is a finished VSL surface, not a debug colour.  It stays
    // visible while a selected wallpaper decodes and if no valid image exists.
    Rectangle {
        objectName: "startupFallback"
        anchors.fill: parent
        gradient: Gradient {
            GradientStop {
                position: 0.0
                color: root.fallbackBaseColor
            }
            GradientStop {
                position: 0.58
                color: root.lightText ? "#1D1713" : "#E7DED0"
            }
            GradientStop {
                position: 1.0
                color: root.lightText ? "#2A1A0F" : "#D8CBBB"
            }
        }
    }

    Rectangle {
        width: root.width * 0.58
        height: root.height
        gradient: Gradient {
            orientation: Gradient.Horizontal
            GradientStop { position: 0.0; color: "#2EFF6600" }
            GradientStop { position: 0.52; color: "#0AFF6600" }
            GradientStop { position: 1.0; color: "#00FF6600" }
        }
        visible: root.startupScreen.fallback || wallpaper.status !== Image.Ready
    }

    Image {
        id: wallpaper
        objectName: "startupWallpaper"
        anchors.fill: parent
        source: root.startupScreen.wallpaperSource
        fillMode: Image.PreserveAspectCrop
        asynchronous: true
        cache: false
        smooth: true
        mipmap: true
        // Decode for the display, not the full camera/phone resolution.  Only
        // one wallpaper is ever loaded at a time.
        sourceSize.width: Math.min(
            2560,
            Math.ceil(root.width * (Screen.devicePixelRatio || 1))
        )
        visible: source !== ""
        opacity: status === Image.Ready ? 1 : 0

        Behavior on opacity { NumberAnimation { duration: 420; easing.type: Easing.OutCubic } }

        onStatusChanged: {
            if (status === Image.Ready) {
                root.startupScreen.noteWallpaperDecoded()
            }
        }
    }

    // A single tint, then two directional washes.  The strong wash covers the
    // measured text footprint; the bottom wash only protects the loader.
    Rectangle {
        anchors.fill: parent
        color: root.startupScreen.tintColor
    }

    Rectangle {
        anchors.fill: parent
        gradient: Gradient {
            orientation: Gradient.Horizontal
            GradientStop { position: 0.0; color: root.startupScreen.scrimStrongColor }
            GradientStop { position: 0.62; color: root.startupScreen.scrimStrongColor }
            GradientStop { position: 0.92; color: root.startupScreen.scrimTransparentColor }
            GradientStop { position: 1.0; color: root.startupScreen.scrimTransparentColor }
        }
    }

    Rectangle {
        anchors.fill: parent
        gradient: Gradient {
            GradientStop { position: 0.0; color: root.startupScreen.scrimTransparentColor }
            GradientStop { position: 0.80; color: root.startupScreen.scrimTransparentColor }
            GradientStop { position: 1.0; color: root.startupScreen.scrimColor }
        }
    }

    MouseArea { anchors.fill: parent }

    // --------------------------------------------------------------- identity
    Row {
        id: brand
        anchors.left: parent.left
        anchors.top: parent.top
        anchors.leftMargin: root.leftMargin
        anchors.topMargin: Math.max(30, Math.min(64, root.height * 0.055))
        spacing: 14

        // The application icon's "LVX" mark, in its own brand colours.
        Image {
            objectName: "startupBrandMark"
            width: root.compact ? 40 : 48
            height: width
            anchors.verticalCenter: parent.verticalCenter
            source: Qt.resolvedUrl("../assets/icon/lvx-512.png")
            sourceSize.width: width * 2
            sourceSize.height: height * 2
            smooth: true
            mipmap: true
            fillMode: Image.PreserveAspectFit
        }

        Column {
            spacing: 2
            anchors.verticalCenter: parent.verticalCenter

            // Text is rendered by Qt at device resolution; there is no raster
            // wordmark to blur at 125% or 150% DPI.
            Text {
                text: "LVX"
                color: root.startupScreen.brandColor
                font.family: Design.uiFamily
                font.pixelSize: Math.round(Math.max(24, Math.min(32, root.height * 0.028)))
                font.weight: Font.Bold
                font.letterSpacing: 5.0
            }

            Text {
                text: "SPEAK IT. SEE IT."
                color: root.startupScreen.supportingColor
                font.family: Design.uiFamily
                font.pixelSize: root.compact ? Design.fontMicro : Design.fontCaption
                font.weight: Font.DemiBold
                font.letterSpacing: 2.4
            }
        }
    }

    // ------------------------------------------------------------ welcome copy
    Column {
        id: content
        anchors.left: parent.left
        anchors.bottom: loadingRow.top
        anchors.leftMargin: root.leftMargin
        anchors.bottomMargin: root.compact ? 24 : 42
        width: Math.min(root.width - root.leftMargin * 2, Math.max(500, root.width * 0.52))
        spacing: root.compact ? 13 : 17

        Text {
            text: "Welcome to LVX"
            color: root.startupScreen.statusColor
            font.family: Design.uiFamily
            font.pixelSize: Math.round(Math.max(12, Math.min(15, root.height * 0.014)))
            font.weight: Font.DemiBold
            font.letterSpacing: 2.2
        }

        Text {
            objectName: "startupHeadline"
            width: parent.width
            text: "Your congregation shouldn't have to wait for the page."
            color: root.startupScreen.headlineColor
            wrapMode: Text.WordWrap
            textFormat: Text.PlainText
            font.family: Design.uiFamily
            font.pixelSize: root.headlineSize
            font.weight: Font.Bold
            font.letterSpacing: -root.headlineSize * 0.023
            lineHeight: 1.02
        }

        Text {
            objectName: "startupSupport"
            width: Math.min(parent.width, 560)
            text: "LVX opens the verse as you say it."
            color: root.startupScreen.supportingColor
            wrapMode: Text.WordWrap
            textFormat: Text.PlainText
            font.family: Design.uiFamily
            font.pixelSize: root.supportingSize
            font.weight: Font.Normal
            lineHeight: 1.35
        }

        Column {
            objectName: "startupFailure"
            width: parent.width
            spacing: 10
            visible: App.startup.failed

            Text {
                width: Math.min(parent.width, 560)
                text: App.startup.error
                color: root.startupScreen.supportingColor
                wrapMode: Text.WordWrap
                textFormat: Text.PlainText
                font.family: Design.uiFamily
                font.pixelSize: Design.fontBody
                lineHeight: 1.35
            }

            Row {
                spacing: 10

                Rectangle {
                    width: retryLabel.implicitWidth + 30
                    height: Math.round(34 * Design.uiScale)
                    radius: 5
                    color: root.startupScreen.accentColor

                    Text {
                        id: retryLabel
                        anchors.centerIn: parent
                        text: "Retry"
                        color: root.startupScreen.accentTextColor
                        font.family: Design.uiFamily
                        font.pixelSize: Design.fontLabel
                        font.weight: Font.DemiBold
                    }

                    MouseArea {
                        anchors.fill: parent
                        cursorShape: Qt.PointingHandCursor
                        onClicked: App.startup.retry()
                    }
                }

                Rectangle {
                    width: exitLabel.implicitWidth + 30
                    height: Math.round(34 * Design.uiScale)
                    radius: 5
                    color: "transparent"
                    border.width: 1
                    border.color: root.startupScreen.supportingColor

                    Text {
                        id: exitLabel
                        anchors.centerIn: parent
                        text: "Exit LVX"
                        color: root.startupScreen.supportingColor
                        font.family: Design.uiFamily
                        font.pixelSize: Design.fontLabel
                        font.weight: Font.DemiBold
                    }

                    MouseArea {
                        anchors.fill: parent
                        cursorShape: Qt.PointingHandCursor
                        onClicked: App.quit()
                    }
                }
            }
        }
    }

    // ----------------------------------------------------------- loading mark
    Row {
        id: loadingRow
        anchors.left: parent.left
        anchors.bottom: parent.bottom
        anchors.leftMargin: root.leftMargin
        anchors.bottomMargin: root.bottomMargin
        spacing: 12

        Item {
            width: Math.round(30 * Design.uiScale)
            height: 12
            anchors.verticalCenter: parent.verticalCenter

            Rectangle {
                anchors.verticalCenter: parent.verticalCenter
                width: parent.width
                height: 2
                radius: 1
                color: root.startupScreen.supportingColor
                opacity: 0.35
            }

            Rectangle {
                id: loaderSegment
                y: (parent.height - height) / 2
                width: App.startup.ready ? parent.width : 10
                height: 2
                radius: 1
                color: root.startupScreen.accentColor

                Behavior on width { NumberAnimation { duration: 220; easing.type: Easing.OutCubic } }

                SequentialAnimation on x {
                    running: App.startup.active
                        && !App.startup.failed
                        && !App.startup.ready
                    loops: Animation.Infinite
                    NumberAnimation {
                        from: 0
                        to: loaderSegment.parent.width - loaderSegment.width
                        duration: 1150
                        easing.type: Easing.InOutQuad
                    }
                    NumberAnimation {
                        from: loaderSegment.parent.width - loaderSegment.width
                        to: 0
                        duration: 1150
                        easing.type: Easing.InOutQuad
                    }
                }
            }
        }

        Text {
            objectName: "startupStatus"
            anchors.verticalCenter: parent.verticalCenter
            text: App.startup.failed
                ? "Startup needs attention"
                : (App.startup.ready ? "Ready"
                    : (App.startup.detail !== "" ? App.startup.detail : "Opening LVX"))
            color: root.startupScreen.statusColor
            font.family: Design.uiFamily
            font.pixelSize: Design.fontLabel
            font.weight: Font.Medium
            font.letterSpacing: 0.35
        }
    }
}
