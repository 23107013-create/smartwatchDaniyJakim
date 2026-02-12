package com.watch;

import javafx.animation.Animation;
import javafx.animation.Interpolator;
import javafx.animation.KeyFrame;
import javafx.animation.KeyValue;
import javafx.animation.Timeline;
import javafx.application.Application;
import javafx.application.Platform;
import javafx.geometry.Pos;
import javafx.scene.Scene;
import javafx.scene.effect.DropShadow;
import javafx.scene.layout.StackPane;
import javafx.scene.paint.Color;
import javafx.scene.shape.SVGPath;
import javafx.scene.text.Font;
import javafx.scene.text.Text;
import javafx.stage.Stage;
import javafx.util.Duration;

import java.io.BufferedReader;
import java.io.IOException;
import java.io.InputStreamReader;
import java.net.Socket;
import java.nio.charset.StandardCharsets;
import java.util.concurrent.atomic.AtomicBoolean;

public class HeartApp extends Application {

    private static final int DEFAULT_BPM = 72;
    private static final int MIN_BPM = 40;
    private static final int MAX_BPM = 220;
    private static final int SCENE_SIZE = 300;
    private static final double HEART_BASE_SCALE = 1.35;
    private static final double HEART_PULSE_SCALE = 1.48;
    private static final String HOST = "127.0.0.1";
    private static final int PORT = 50505;
    private static final int RECONNECT_DELAY_MS = 700;
    private static final Duration HEARTBEAT_RISE_FACTOR = Duration.seconds(0.20);
    private static final Duration HEARTBEAT_FALL_FACTOR = Duration.seconds(0.55);

    private volatile int bpm = DEFAULT_BPM;
    private int animatedBpm = DEFAULT_BPM;
    private Timeline pulse;
    private Thread listenerThread;
    private final AtomicBoolean running = new AtomicBoolean(true);

    @Override
    public void start(Stage stage) {
        SVGPath heart = new SVGPath();
        heart.setContent("M 50 15 C 35 -5 0 0 0 30 C 0 55 25 70 50 90 C 75 70 100 55 100 30 C 100 0 65 -5 50 15 Z");
        heart.setFill(Color.rgb(255, 0, 90));
        heart.setScaleX(HEART_BASE_SCALE);
        heart.setScaleY(HEART_BASE_SCALE);

        DropShadow ds = new DropShadow();
        ds.setRadius(24);
        ds.setColor(Color.rgb(255, 0, 90, 0.55));
        heart.setEffect(ds);

        Text bpmText = new Text(DEFAULT_BPM + " BPM");
        bpmText.setFill(Color.rgb(240, 240, 240));
        bpmText.setFont(Font.font("Segoe UI", 24));

        StackPane root = new StackPane(heart, bpmText);
        root.setStyle("-fx-background-color: #000000;");
        StackPane.setAlignment(bpmText, Pos.BOTTOM_CENTER);
        bpmText.setTranslateY(-22);

        Scene scene = new Scene(root, SCENE_SIZE, SCENE_SIZE);
        stage.setTitle("Heart Animation (JavaFX) - Synced");
        stage.setScene(scene);
        stage.show();

        pulse = createPulseTimeline(heart, bpm);
        pulse.play();

        listenerThread = new Thread(() -> listenBpmFromPython(bpmText, heart), "bpm-listener");
        listenerThread.setDaemon(true);
        listenerThread.start();

        stage.setOnCloseRequest(event -> shutdown());
    }

    private Timeline createPulseTimeline(SVGPath heart, int bpmNow) {
        double secondsPerBeat = 60.0 / clampBpm(bpmNow);

        KeyValue upX = new KeyValue(heart.scaleXProperty(), HEART_PULSE_SCALE, Interpolator.EASE_OUT);
        KeyValue upY = new KeyValue(heart.scaleYProperty(), HEART_PULSE_SCALE, Interpolator.EASE_OUT);
        KeyValue dnX = new KeyValue(heart.scaleXProperty(), HEART_BASE_SCALE, Interpolator.EASE_IN);
        KeyValue dnY = new KeyValue(heart.scaleYProperty(), HEART_BASE_SCALE, Interpolator.EASE_IN);

        KeyFrame kf1 = new KeyFrame(scaleDuration(secondsPerBeat, HEARTBEAT_RISE_FACTOR), upX, upY);
        KeyFrame kf2 = new KeyFrame(scaleDuration(secondsPerBeat, HEARTBEAT_FALL_FACTOR), dnX, dnY);

        Timeline tl = new Timeline(kf1, kf2);
        tl.setCycleCount(Animation.INDEFINITE);
        return tl;
    }

    private void retimePulse(SVGPath heart, int newBpm) {
        int normalizedBpm = clampBpm(newBpm);
        if (pulse != null && normalizedBpm == animatedBpm) {
            return;
        }
        if (pulse != null) {
            pulse.stop();
        }
        pulse = createPulseTimeline(heart, normalizedBpm);
        pulse.play();
        animatedBpm = normalizedBpm;
    }

    private void listenBpmFromPython(Text bpmText, SVGPath heart) {
        while (running.get()) {
            try (Socket sock = new Socket(HOST, PORT);
                 BufferedReader br = new BufferedReader(
                     new InputStreamReader(sock.getInputStream(), StandardCharsets.UTF_8))) {

                String line;
                while (running.get() && (line = br.readLine()) != null) {
                    Integer parsed = parseBpm(line);
                    if (parsed == null) {
                        continue;
                    }
                    int newBpm = clampBpm(parsed);
                    bpm = newBpm;

                    Platform.runLater(() -> {
                        if (!running.get()) {
                            return;
                        }
                        bpmText.setText(newBpm + " BPM");
                        retimePulse(heart, newBpm);
                    });
                }

            } catch (IOException e) {
                sleepBeforeReconnect();
            }
        }
    }

    private Integer parseBpm(String line) {
        try {
            return Integer.parseInt(line.trim());
        } catch (NumberFormatException ignored) {
            return null;
        }
    }

    private Duration scaleDuration(double secondsPerBeat, Duration factor) {
        return Duration.seconds(secondsPerBeat * factor.toSeconds());
    }

    private int clampBpm(int rawBpm) {
        return Math.max(MIN_BPM, Math.min(MAX_BPM, rawBpm));
    }

    private void sleepBeforeReconnect() {
        try {
            Thread.sleep(RECONNECT_DELAY_MS);
        } catch (InterruptedException ie) {
            Thread.currentThread().interrupt();
            running.set(false);
        }
    }

    private void shutdown() {
        running.set(false);
        if (listenerThread != null) {
            listenerThread.interrupt();
        }
        if (pulse != null) {
            pulse.stop();
        }
    }

    @Override
    public void stop() {
        shutdown();
    }

    public static void main(String[] args) {
        launch();
    }
}
