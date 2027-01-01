

import { createRouter, createWebHistory } from 'vue-router';

import Settings from '@/services/Settings';
import usePlayerStore from '@/stores/PlayerStore';
import useUserStore from '@/stores/UserStore';
import Utils from '@/utils';


// Vue Router v4
// ref: https://router.vuejs.org/guide/

const router = createRouter({

    // ルーティングのベース URL
    history: createWebHistory(import.meta.env.BASE_URL),

    // ルーティング設定
    routes: [
        {
            path: '/',
            redirect: '/tv/',
        },
        {
            path: '/tv/',
            name: 'TV Home',
            component: () => import('@/views/TV/Home.vue'),
        },
        {
            path: '/tv/watch/:display_channel_id',
            name: 'TV Watch',
            component: () => import('@/views/TV/Watch.vue'),
        },
        {
            path: '/tv/search',
            name: 'TV Search',
            component: () => import('@/views/TV/Search.vue'),
        },
        {
            path: '/videos/',
            name: 'Videos Home',
            component: () => import('@/views/Videos/Home.vue'),
        },
        {
            path: '/videos/recording',
            name: 'Videos Recording',
            component: () => import('@/views/Videos/Recording.vue'),
        },
        {
            path: '/videos/search',
            name: 'Videos Search',
            component: () => import('@/views/Videos/Search.vue'),
        },
        {
            path: '/videos/programs',
            name: 'Videos Programs',
            component: () => import('@/views/Videos/Programs.vue'),
        },
        {
            path: '/videos/week',
            name: 'Videos Week Kanban',
            component: () => import('@/views/Videos/WeekKanban.vue'),
        },
        {
            path: '/series/on-air/:series_id?',
            name: 'On Air Series',
            component: () => import('@/views/Series/OnAir.vue'),
        },
        {
            path: '/videos/series',
            name: 'Videos Series',
            component: () => import('@/views/Videos/Series.vue'),
        },
        {
            path: '/videos/series/:series_id',
            name: 'Videos Series Detail',
            component: () => import('@/views/Videos/SeriesDetail.vue'),
        },
        {
            path: '/videos/watch/:video_id',
            name: 'Videos Watch',
            component: () => import('@/views/Videos/Watch.vue'),
        },
        {
            path: '/timetable/',
            name: 'TimeTable',
            component: () => import('@/views/TimeTable.vue'),
        },
        {
            path: '/reservations/',
            name: 'Reservations',
            component: () => import('@/views/Reservations/Home.vue'),
        },
        {
            path: '/reservations/all',
            name: 'Reservations All',
            component: () => import('@/views/Reservations/Reservations.vue'),
        },
        {
            path: '/reservations/conditions',
            name: 'Reservation Conditions',
            component: () => import('@/views/Reservations/ReservationConditions.vue'),
        },
        {
            path: '/reservations/anime-seasons',
            name: 'Reservations Anime Seasons',
            component: () => import('@/views/Reservations/AnimeSeasons.vue'),
        },
        {
            path: '/reservations/week',
            name: 'Reservations Week',
            component: () => import('@/views/Reservations/WeekKanban.vue'),
        },
        {
            path: '/encoding/',
            name: 'Encoding',
            component: () => import('@/views/Encoding/Home.vue'),
        },
        {
            path: '/captures/',
            name: 'Captures',
            component: () => import('@/views/Captures.vue'),
        },
        {
            path: '/captures/search',
            name: 'Captures Search',
            component: () => import('@/views/Captures.vue'),
        },
        {
            path: '/captures/folders/:folder_id',
            name: 'Captures Folder',
            component: () => import('@/views/Captures.vue'),
        },
        {
            path: '/mylist/',
            name: 'Mylist',
            component: () => import('@/views/Mylist.vue'),
        },
        {
            path: '/offline-videos/',
            name: 'Offline Videos',
            component: () => import('@/views/OfflineVideos.vue'),
        },
        {
            path: '/watched-history/',
            name: 'Watched History',
            component: () => import('@/views/WatchedHistory.vue'),
        },
        {
            path: '/mypage/',
            name: 'MyPage',
            component: () => import('@/views/MyPage.vue'),
        },
        {
            path: '/settings/',
            name: 'Settings Index',
            component: () => import('@/views/Settings/Index.vue'),
            beforeEnter: (to, from, next) => {
                // スマホ縦画面・スマホ横画面・タブレット縦画面では設定一覧画面を表示する（画面サイズの関係）
                if (Utils.isSmartphoneVertical() || Utils.isSmartphoneHorizontal() || Utils.isTabletVertical()) {
                    next();  // 通常通り遷移
                    return;
                }
                // それ以外の画面サイズでは全般設定にリダイレクト
                next({path: '/settings/general/'});
            }
        },
        {
            path: '/settings/general',
            name: 'Settings General',
            component: () => import('@/views/Settings/General.vue'),
        },
        {
            path: '/settings/quality',
            name: 'Settings Quality',
            component: () => import('@/views/Settings/Quality.vue'),
        },
        {
            path: '/settings/caption',
            name: 'Settings Caption',
            component: () => import('@/views/Settings/Caption.vue'),
        },
        {
            path: '/settings/data-broadcasting',
            name: 'Settings Data Broadcasting',
            component: () => import('@/views/Settings/DataBroadcasting.vue'),
        },
        {
            path: '/settings/capture',
            name: 'Settings Capture',
            component: () => import('@/views/Settings/Capture.vue'),
        },
        {
            path: '/settings/account',
            name: 'Settings Account',
            component: () => import('@/views/Settings/Account.vue'),
        },
        {
            path: '/settings/jikkyo',
            name: 'Settings Jikkyo',
            component: () => import('@/views/Settings/Jikkyo.vue'),
        },
        {
            path: '/settings/bangumi',
            name: 'Settings Bangumi',
            component: () => import('@/views/Settings/Bangumi.vue'),
        },
        {
            path: '/settings/twitter',
            name: 'Settings Twitter',
            component: () => import('@/views/Settings/Twitter.vue'),
        },
        {
            path: '/settings/notification',
            name: 'Settings Notification',
            component: () => import('@/views/Settings/Notification.vue'),
        },
        {
            path: '/settings/server',
            name: 'Settings Server',
            component: () => import('@/views/Settings/Server.vue'),
        },
        {
            path: '/settings/encoding',
            name: 'Settings Encoding',
            component: () => import('@/views/Settings/Encoding.vue'),
        },
        {
            path: '/login/',
            name: 'Login',
            component: () => import('@/views/Login.vue'),
        },
        {
            path: '/pair/',
            name: 'Device Pairing',
            component: () => import('@/views/Pair.vue'),
        },
        {
            path: '/register/',
            name: 'Register',
            component: () => import('@/views/Register.vue'),
        },
        {
            path: '/:pathMatch(.*)*',
            name: 'NotFound',
            component: () => import('@/views/NotFound.vue'),
        },
    ],

    // ページ遷移時のスクロールの挙動の設定
    scrollBehavior(to, from, savedPosition) {
        if (savedPosition) {
            // 戻る/進むボタンが押されたときは保存されたスクロール位置を使う
            return savedPosition;
        } else {
            // それ以外は常に先頭にスクロールする
            return {top: 0, left: 0};
        }
    }
});

// ログイン必須設定のキャッシュ
// 初回アクセス時にサーバー設定を取得してキャッシュし、以降はキャッシュを利用する
let require_login_checked = false;
let require_login = false;

// ログイン必須設定が有効な場合、未ログインユーザーをログインページにリダイレクトするガード
router.beforeEach(async (to, from, next) => {

    // ログイン / 登録ページは常にアクセス可能
    if (to.path === '/login/' || to.path === '/register/') {
        next();
        return;
    }

    // 初回のみサーバー設定を取得してキャッシュする
    if (!require_login_checked) {
        const settings = await Settings.fetchServerSettings();
        if (settings) {
            require_login = settings.server.require_login;
        }
        require_login_checked = true;
    }

    // ログイン必須設定が有効な場合、未ログインならログインページにリダイレクト
    if (require_login) {
        const user_store = useUserStore();
        if (!user_store.is_logged_in) {
            // アクセストークンがあればユーザー情報を取得してログイン状態を復元する
            if (Utils.getAccessToken() !== null) {
                await user_store.fetchUser();
            }
            // ログイン状態の復元に失敗した場合、ログインページにリダイレクト
            if (!user_store.is_logged_in) {
                next({ path: '/login/', query: { redirect: to.fullPath } });
                return;
            }
        }
    }

    next();
});

// ルーティングの変更時に View Transitions API を適用する
// ref: https://developer.mozilla.org/ja/docs/Web/API/View_Transitions_API
router.beforeResolve((to, from, next) => {
    // View Transition API を適用しないルートの prefix
    // to と from の両方のパスがこの prefix で始まる場合は View Transition API を適用しない
    const no_transition_routes = [
        '/tv/watch/',
        '/videos/watch/',
    ];
    // ミニプレイヤーへの縮小と視聴画面への復帰では、遷移アニメーションの間に再生中の映像が止まって見えるため適用しない
    const player_store = usePlayerStore();
    const is_mini_player_transition = player_store.is_minimizing === true ||
        (player_store.is_mini_player === true && no_transition_routes.some((route) => to.path.startsWith(route)));
    if (document.startViewTransition && is_mini_player_transition === false && !no_transition_routes.some((route) => to.path.startsWith(route) && from.path.startsWith(route))) {
        document.startViewTransition(() => {
            next();
        });
    } else {
        next();
    }
});

export default router;
