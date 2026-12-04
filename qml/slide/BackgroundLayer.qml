import QtQuick

/*
 * Background layer: solid colour, two-stop linear gradient at any angle, or a
 * cover-fitted image, followed by an optional colour overlay. Everything is
 * resolution independent; the image is never stretched (PreserveAspectCrop).
 */
Item {
    id: root

    property var theme: null

    clip: true

    readonly property bool gradientActive: root.theme !== null && root.theme.backgroundType === 1
    readonly property bool imageActive: root.theme !== null && root.theme.backgroundType === 2

    Rectangle {
        anchors.fill: parent
        color: root.theme ? root.theme.backgroundColor : "#000000"
    }

    Item {
        id: gradientLayer

        visible: root.gradientActive
        // A square as wide as the parent's diagonal covers every corner at every
        // gradient angle (a 1.5x rectangle left a dark triangle at 135 degrees).
        width: Math.hypot(parent.width, parent.height)
        height: width
        anchors.centerIn: parent
        // CSS gradient angles are measured from "to top"; Qt's Gradient runs
        // top-to-bottom, hence the 180 degree offset.
        rotation: root.theme ? root.theme.backgroundAngle - 180 : 0

        // The square is larger than the frame, so the raw 0..1 ramp would only
        // show its middle. The stops are narrowed to the band the frame actually
        // covers, keeping the first colour on the leading edge at every angle.
        readonly property real theta: (root.theme ? root.theme.backgroundAngle - 180 : 0) * Math.PI / 180
        readonly property real span: Math.abs(parent.width * Math.sin(theta)) + Math.abs(parent.height * Math.cos(theta))
        readonly property real firstStop: Math.max(0, (width - span) / (2 * width))
        readonly property real lastStop: Math.min(1, (width + span) / (2 * width))

        Rectangle {
            anchors.fill: parent
            gradient: Gradient {
                GradientStop { position: gradientLayer.firstStop; color: root.theme ? root.theme.backgroundColor : "#000000" }
                GradientStop { position: gradientLayer.lastStop; color: root.theme ? root.theme.backgroundColor2 : "#000000" }
            }
        }
    }

    Image {
        anchors.fill: parent
        visible: root.imageActive && source.toString() !== ""
        source: root.theme ? root.theme.backgroundImageSource : ""
        fillMode: Image.PreserveAspectCrop
        asynchronous: false
        cache: true
        smooth: true
    }

    Rectangle {
        anchors.fill: parent
        color: root.theme ? root.theme.overlayColor : "#000000"
        opacity: root.theme ? root.theme.overlayOpacity : 0
    }
}
