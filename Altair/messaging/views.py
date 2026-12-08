from datetime import timedelta

from django.contrib import messages
from django.contrib.auth import get_user_model
from django.contrib.auth.decorators import login_required
from django.db import transaction
from django.db.models import Q
from django.http import HttpResponseForbidden, JsonResponse
from django.shortcuts import get_object_or_404, redirect, render
from django.urls import reverse
from django.utils.dateformat import format as date_format
from django.utils.http import url_has_allowed_host_and_scheme
from django.utils.timezone import localtime
from django.views.decorators.http import require_GET, require_POST

from notifications.models import Notification

from users.privacy import visible_picture_url

from .club_chats import club_chats_for
from .directory import DirectoryFilterForm, class_standing, discoverable_students, filter_students, is_filtering
from .forms import ConnectionRequestForm, MessageForm
from .models import Block, Connection, Conversation, Message, MessageReaction
from .permissions import blocked_user_ids, can_message, live_inquiries_by_conversation, messageable_user_ids
from .safety import warning_for
from .suggestions import rank_students
from .templatetags.messaging_extras import day_label

User = get_user_model()

# How many suggestions Find & Connect shows before you search or filter
SUGGESTION_LIMIT = 5
# Most students a search or filter lists at once; the best matches come first
RESULT_LIMIT = 50


@login_required
def inbox(request):
    directory_form = DirectoryFilterForm(request.GET or None)
    filters = directory_form.filters()
    searching = is_filtering(filters)

    incoming_requests = list(
        Connection.objects.filter(receiver=request.user, status="PENDING")
        .select_related("requester__profile")
    )
    sent_requests = list(
        Connection.objects.filter(requester=request.user, status="PENDING")
        .select_related("receiver__profile")
    )

    my_connections = request.GET.get("tab") == "connections"

    # Direction matters for pending requests, so the directory can say "Requested" vs "Respond"
    connection_status_map = {}
    for conn in Connection.objects.filter(Q(requester=request.user) | Q(receiver=request.user)):
        if conn.requester_id == request.user.id:
            other_id = conn.receiver_id
            status = "SENT" if conn.status == "PENDING" else conn.status
        else:
            other_id = conn.requester_id
            status = "RECEIVED" if conn.status == "PENDING" else conn.status
        connection_status_map[other_id] = status

    # Only list threads you can still message in: connections, plus live marketplace inquiries.
    # Removed connections and closed inquiries drop out of the inbox.
    messageable_ids = messageable_user_ids(request.user)
    inquiries_by_conv = live_inquiries_by_conversation(request.user)
    conversations = []
    for conv in request.user.conversations.prefetch_related("messages", "participants").order_by("-updated_at"):
        # Templates can't pass request.user to get_other_participant(), so resolve it here
        conv.other_user = conv.get_other_participant(request.user)
        if conv.other_user is None or conv.other_user.id not in messageable_ids:
            continue
        conv.is_connected = connection_status_map.get(conv.other_user.id) == "ACCEPTED"
        conv.listings = [inquiry.listing for inquiry in inquiries_by_conv.get(conv.id, [])]
        thread = list(conv.messages.all())
        conv.last_message = thread[-1] if thread else None
        conv.unread_count = sum(
            1 for m in thread if not m.is_read and m.sender_id != request.user.id
        )
        conversations.append(conv)

    # Find & Connect is for meeting new students, so existing connections never show up there.
    # Pending requests still show in results so you can see where you stand.
    accepted_ids = [pk for pk, status in connection_status_map.items() if status == "ACCEPTED"]
    if my_connections:
        students = User.objects.filter(pk__in=accepted_ids, is_active=True).exclude(
            pk__in=blocked_user_ids(request.user)
        ).select_related("profile").order_by("first_name", "last_name", "username")
        other_users = list(filter_students(students, filters, connected=True))
    else:
        students = discoverable_students(request.user).exclude(pk__in=accepted_ids)
        other_users = list(filter_students(students, filters))
    for u in other_users:
        u.connection_status = connection_status_map.get(u.id)
        u.class_standing = class_standing(getattr(getattr(u, "profile", None), "class_year", None))

    result_count = len(other_users)
    if not my_connections:
        other_users = rank_students(request.user, other_users)
        if searching:
            other_users = other_users[:RESULT_LIMIT]
        else:
            other_users = [u for u in other_users if u.connection_status is None][:SUGGESTION_LIMIT]
            result_count = len(other_users)

    # Group chats from the clubs you're in; each row links to that club's chat tab
    club_chats = club_chats_for(request.user)

    context = {
        "incoming_requests": incoming_requests,
        "sent_requests": sent_requests,
        "conversations": conversations,
        "total_unread": sum(conv.unread_count for conv in conversations),
        "club_chats": club_chats,
        "club_unread": sum(chat.unread_count for chat in club_chats),
        "other_users": other_users,
        "result_count": result_count,
        "result_limit": RESULT_LIMIT,
        "directory_form": directory_form,
        "filters": filters,
        "filter_count": sum(bool(filters[k]) for k in ("major", "year", "club", "interests")),
        "searching": searching,
        "my_connections": my_connections,
        "showing_suggestions": not searching and not my_connections,
    }
    return render(request, "messaging/inbox.html", context)


@login_required
def send_connection_request(request, receiver_id):
    receiver = get_object_or_404(User, id=receiver_id)

    if receiver == request.user:
        messages.error(request, "You cannot send a connection request to yourself.")
        return redirect("inbox")

    if Block.objects.filter(blocker=request.user, blocked=receiver).exists():
        messages.error(request, f"You blocked {receiver.get_full_name() or receiver.username}. Unblock them in Settings to connect.")
        return redirect("inbox")
    if Block.objects.filter(blocker=receiver, blocked=request.user).exists():
        # Don't reveal that they blocked you
        messages.error(request, "You can't send a connection request to this student.")
        return redirect("inbox")

    existing_connection = Connection.objects.filter(
        requester=request.user, receiver=receiver
    ).first() or Connection.objects.filter(
        requester=receiver, receiver=request.user
    ).first()

    if existing_connection and existing_connection.status == "ACCEPTED":
        messages.info(request, f"You are already connected with {receiver.get_full_name() or receiver.username}.")
        return redirect("inbox")
    if existing_connection and existing_connection.status == "PENDING":
        messages.info(request, f"A connection request with {receiver.get_full_name() or receiver.username} is already pending.")
        return redirect("inbox")

    if request.method == "POST":
        # A declined request can be re-sent; reuse its row to respect the unique constraint
        form = ConnectionRequestForm(request.POST, instance=existing_connection)
        if form.is_valid():
            conn = form.save(commit=False)
            conn.requester = request.user
            conn.receiver = receiver
            conn.status = "PENDING"
            conn.save()
            messages.success(request, f"Connection request sent to {receiver.get_full_name() or receiver.username}!")
            if request.POST.get("from_profile") == "1":
                return redirect("student_profile", user_id=receiver.pk)
            return redirect("inbox")
    else:
        form = ConnectionRequestForm()

    return render(request, "messaging/send_request.html", {"form": form, "receiver": receiver})


@login_required
def respond_connection_request(request, connection_id):
    connection = get_object_or_404(Connection, id=connection_id, receiver=request.user)

    if request.method == "POST":
        action = request.POST.get("action")
        if action == "accept":
            connection.status = "ACCEPTED"
            connection.save()
            
            # Automatically create or fetch conversation thread
            conversation = Conversation.get_or_create_for_users(
                connection.requester, connection.receiver
            )
            messages.success(
                request,
                f"Accepted connection with {connection.requester.get_full_name() or connection.requester.username}!"
            )
            return redirect("conversation_detail", conversation_id=conversation.id)

        elif action == "decline":
            connection.status = "DECLINED"
            connection.save()
            messages.info(request, "Connection request declined.")

    return redirect("inbox")


@login_required
def cancel_connection_request(request, connection_id):
    connection = get_object_or_404(
        Connection, id=connection_id, requester=request.user, status="PENDING"
    )
    if request.method == "POST":
        receiver = connection.receiver
        connection.delete()
        messages.info(request, f"Withdrew your request to {receiver.get_full_name() or receiver.username}.")
    return redirect("inbox")


@login_required
def remove_connection(request, user_id):
    other_user = get_object_or_404(User, id=user_id)
    connection = get_object_or_404(
        Connection,
        Q(requester=request.user, receiver=other_user) | Q(requester=other_user, receiver=request.user),
        status="ACCEPTED",
    )
    other_name = other_user.get_full_name() or other_user.username

    return_url = reverse("inbox")
    if request.GET.get("tab") == "connections":
        return_url = reverse("inbox", query=request.GET, fragment="find-students")

    if request.method == "POST":
        # Deleting the row frees the unique constraint so either student can reconnect later.
        # The conversation is kept, so history returns if they reconnect, but it stays locked until then.
        connection.delete()
        messages.success(request, f"Removed {other_name} from your connections.")
        return redirect(return_url)

    return render(
        request,
        "messaging/remove_connection.html",
        {"other_user": other_user, "connection": connection, "return_url": return_url},
    )


@login_required
def block_user(request, user_id):
    other_user = get_object_or_404(User, id=user_id)
    if other_user == request.user:
        messages.error(request, "You cannot block yourself.")
        return redirect("inbox")
    other_name = other_user.get_full_name() or other_user.username
    # Where Cancel goes, e.g. back to their profile; after blocking, that page is hidden, so it's Messages
    back_url = request.GET.get("next", "")
    if not url_has_allowed_host_and_scheme(back_url, allowed_hosts={request.get_host()},
                                           require_https=request.is_secure()):
        back_url = reverse("inbox")

    if request.method == "POST":
        with transaction.atomic():
            # Ends any connection or pending request between you, in either direction
            Connection.objects.filter(
                Q(requester=request.user, receiver=other_user) | Q(requester=other_user, receiver=request.user)
            ).delete()
            Block.objects.get_or_create(blocker=request.user, blocked=other_user)
        messages.success(request, f"Blocked {other_name}. You can unblock them in Settings.")
        return redirect("inbox")

    return render(request, "messaging/block_user.html", {"other_user": other_user, "back_url": back_url})


@login_required
def unblock_user(request, user_id):
    block = get_object_or_404(Block, blocker=request.user, blocked_id=user_id)
    if request.method == "POST":
        other_name = block.blocked.get_full_name() or block.blocked.username
        block.delete()
        messages.success(request, f"Unblocked {other_name}. You can send them a connection request again.")
    return redirect("account_settings")


# Same grouping window as club chat: back-to-back messages from one sender share a bubble identity
GROUP_WINDOW = timedelta(seconds=120)


def chat_identity(user, viewer):
    """Name, avatar and initials shared by the chat header and bubbles, as the viewer may see them."""
    name = user.get_full_name() or user.username
    return {
        "sender": name,
        "avatar_url": visible_picture_url(viewer, user),
        "initials": "".join(word[0] for word in name.split()[:2]).upper(),
    }


def continues(message, previous):
    """True when the message tucks under the previous bubble instead of repeating avatar and name."""
    if previous is None or message.sender_id != previous.sender_id:
        return False
    if message.is_listing_card or previous.is_listing_card:
        return False
    # A day divider sits between messages on different days, so never group across one
    if localtime(message.timestamp).date() != localtime(previous.timestamp).date():
        return False
    return timedelta(0) <= message.timestamp - previous.timestamp <= GROUP_WINDOW


def mark_conversation_read(conversation, user):
    """Marks the other student's messages read, and clears this chat's message notification with them."""
    conversation.messages.filter(is_read=False).exclude(sender=user).update(is_read=True)
    user.notifications.filter(
        kind=Notification.MESSAGE,
        url=reverse("conversation_detail", args=[conversation.pk]),
        is_read=False,
    ).update(is_read=True)


@login_required
def conversation_detail(request, conversation_id):
    conversation = get_object_or_404(Conversation, id=conversation_id)

    if request.user not in conversation.participants.all():
        return HttpResponseForbidden("You are not a participant in this conversation.")

    other_user = conversation.get_other_participant(request.user)
    if not can_message(request.user, other_user):
        if conversation.inquiries.exists():
            messages.error(request, "This marketplace chat is closed because the item is off the market. "
                                    "Connect with them to keep chatting.")
        else:
            messages.error(request, "Direct messaging is disabled because you are no longer connected.")
        return redirect("inbox")

    # Mark incoming unread messages as read
    mark_conversation_read(conversation, request.user)

    if request.method == "POST":
        # Pre-fill sender/conversation so Message.clean() can validate participation
        form = MessageForm(
            request.POST,
            instance=Message(conversation=conversation, sender=request.user),
        )
        if form.is_valid():
            form.save()
            conversation.save()
            return redirect("conversation_detail", conversation_id=conversation.id)
    else:
        form = MessageForm()

    form.fields["content"].widget.attrs.update({
        "placeholder": f"Message {other_user.first_name or other_user.username}…",
        "autofocus": True,
    })

    chat_messages = list(conversation.messages.select_related("listing").prefetch_related("reactions"))
    identities = {u.pk: chat_identity(u, request.user) for u in (request.user, other_user)}
    is_marketplace_chat = conversation.inquiries.exists()
    previous = None
    for m in chat_messages:
        m.card_kicker = card_kicker(m, request.user, other_user)
        m.safety_warning = warning_for(m, request.user, is_marketplace_chat)
        m.identity = identities[m.sender_id]
        m.continuation = continues(m, previous)
        m.reaction_summary = reaction_summary(m, request.user)
        previous = m
    my_messages = [m for m in chat_messages if m.sender_id == request.user.id]
    connection = Connection.objects.filter(
        Q(requester=request.user, receiver=other_user) | Q(requester=other_user, receiver=request.user),
        status="ACCEPTED",
    ).first()

    context = {
        "conversation": conversation,
        "other_user": other_user,
        "chat_messages": chat_messages,
        "other_identity": identities[other_user.pk],
        # Only the newest sent message carries a Sent/Read receipt
        "last_sent_id": my_messages[-1].id if my_messages else None,
        "connected_since": connection.updated_at if connection else None,
        "inquiries": live_inquiries_by_conversation(request.user).get(conversation.id, []),
        # Reporting is a marketplace feature, so plain DMs between connections don't offer it
        "is_marketplace_chat": is_marketplace_chat,
        "form": form,
    }
    return render(request, "messaging/conversation_detail.html", context)


@login_required
def conversation_poll(request, conversation_id):
    """JSON feed polled by the chat page for new messages and read receipts."""
    conversation = get_object_or_404(Conversation, id=conversation_id)

    if request.user not in conversation.participants.all():
        return JsonResponse({"error": "You are not a participant in this conversation."}, status=403)

    other_user = conversation.get_other_participant(request.user)
    if not can_message(request.user, other_user):
        return JsonResponse({"error": "Messaging in this conversation is closed."}, status=403)

    mark_conversation_read(conversation, request.user)

    try:
        after_id = int(request.GET.get("after", 0))
    except ValueError:
        after_id = 0

    new_messages = conversation.messages.filter(id__gt=after_id).select_related("listing").prefetch_related("reactions")
    identities = {u.pk: chat_identity(u, request.user) for u in (request.user, other_user)}
    read_ids = conversation.messages.filter(sender=request.user, is_read=True).values_list("id", flat=True)
    is_marketplace_chat = conversation.inquiries.exists()

    return JsonResponse({
        "messages": [
            {
                "id": m.id,
                "content": m.content,
                "sent": m.sender_id == request.user.id,
                "sender_id": m.sender_id,
                **identities[m.sender_id],
                "is_read": m.is_read,
                "datetime": m.timestamp.isoformat(),
                "time": date_format(localtime(m.timestamp), "g:i A"),
                "day": date_format(localtime(m.timestamp), "Y-m-d"),
                "day_label": day_label(m.timestamp),
                "listing": listing_card(m, request.user, other_user),
                "warning": warning_for(m, request.user, is_marketplace_chat),
                "reaction_url": reverse("message_react", args=[conversation.pk, m.pk]),
                "reactions": reaction_summary(m, request.user),
            }
            for m in new_messages
        ],
        "read_ids": list(read_ids),
    })


def reaction_summary(message, user):
    """Every emoji with its count and whether you picked it; expects message.reactions prefetched."""
    reactions = list(message.reactions.all())
    return [{"emoji": emoji, "label": label,
             "count": sum(r.emoji == emoji for r in reactions),
             "mine": any(r.emoji == emoji and r.user_id == user.pk for r in reactions)}
            for emoji, label in MessageReaction.EMOJIS]


def open_conversation_or_error(request, conversation_id):
    """The conversation if you can still message in it, else a JSON error response."""
    conversation = get_object_or_404(Conversation, id=conversation_id)
    if request.user not in conversation.participants.all():
        return None, JsonResponse({"error": "You are not a participant in this conversation."}, status=403)
    if not can_message(request.user, conversation.get_other_participant(request.user)):
        return None, JsonResponse({"error": "Messaging in this conversation is closed."}, status=403)
    return conversation, None


@login_required
@require_POST
def message_react(request, conversation_id, message_id):
    """Add or remove your reaction; picking a different emoji replaces your old one."""
    conversation, error = open_conversation_or_error(request, conversation_id)
    if error:
        return error
    message = get_object_or_404(conversation.messages, pk=message_id)
    emoji = request.POST.get("emoji")
    action = request.POST.get("action")
    if emoji not in dict(MessageReaction.EMOJIS) or action not in ("add", "remove"):
        return JsonResponse({"error": "Choose a supported reaction and action."}, status=400)
    with transaction.atomic():
        if action == "add":
            message.reactions.update_or_create(user=request.user, defaults={"emoji": emoji})
        else:
            message.reactions.filter(user=request.user, emoji=emoji).delete()
    return JsonResponse({"id": message.pk, "reactions": reaction_summary(message, request.user)})


@login_required
@require_GET
def conversation_reactions(request, conversation_id):
    """Current reactions for up to 100 message ids, polled so the other student's reactions show up live."""
    conversation, error = open_conversation_or_error(request, conversation_id)
    if error:
        return error
    try:
        ids = [int(value) for value in request.GET.get("ids", "").split(",") if value]
    except ValueError:
        return JsonResponse({"error": "Invalid message id."}, status=400)
    if len(ids) > 100:
        return JsonResponse({"error": "Too many messages."}, status=400)
    return JsonResponse({"messages": [
        {"id": m.pk, "reactions": reaction_summary(m, request.user)}
        for m in conversation.messages.filter(pk__in=ids).prefetch_related("reactions")
    ]})


@login_required
def message_connection(request, user_id):
    other_user = get_object_or_404(User, pk=user_id, is_active=True)
    if not Connection.are_connected(request.user, other_user):
        return HttpResponseForbidden("Direct messages require an accepted connection.")
    conversation = Conversation.get_or_create_for_users(request.user, other_user)
    return redirect("conversation_detail", conversation_id=conversation.pk)


def card_kicker(message, viewer, other_user):
    """The label on a marketplace card, from the viewer's side: "Reserved for you", "Asking about", ..."""
    if message.listing_event == "reserved":
        if message.sender_id == viewer.pk:
            return f"Reserved for {other_user.first_name or other_user.username}"
        return "Reserved for you"
    return message.get_listing_event_display()


def listing_card(message, viewer, other_user):
    """Card data for a marketplace message ("Asking about", "Reserved", ...), or None for plain text."""
    if not message.listing_event or message.listing is None:
        return None
    listing = message.listing
    return {
        "event": message.listing_event,
        "kicker": card_kicker(message, viewer, other_user),
        "title": listing.title,
        "price": listing.price_label,
        "url": reverse("marketplace:detail", args=[listing.pk]),
        "photo": listing.photo.url if listing.photo else "",
    }
